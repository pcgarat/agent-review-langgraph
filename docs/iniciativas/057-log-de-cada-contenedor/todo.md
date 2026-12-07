Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: log de cada contenedor desde Servidores

[Spec](spec.md) · [Plan](plan.md)

## Bloque S: `stack-status` lee el log de un contenedor

Checkpoint: `uv run pytest tests/test_stack_logs.py tests/test_stack_status.py` en verde.

- [x] **S1** `stack_launch.py`: extraer `Redactor`. `LaunchLog` delega en él sin cambiar su contrato ni el resultado de sus tests (`redact`, `reveal`, `add`, `snapshot`): `reveal` sigue quitando de la lista el secreto que forma parte de un texto público. El log de un contenedor no usa `reveal`
- [x] **S2** `stack_status/logs.py`: `parse_frame` (cabecera de 8 bytes, tramas partidas entre dos lecturas), `decode`, `parse_time` (nanosegundos → ISO-8601) y `log_lines` que separa stdout (`stream: "stdout"`) y stderr (`stream: "stderr"`)
- [x] **S3** `stack_status/logs.py`: `log_lines` autodetecta TTY (cuerpo sin trama) y lee el texto entero sin partir líneas. Si el cuerpo viene cortado y no empieza por cabecera, descarta hasta la primera cabecera válida; si no hay ninguna, lo trata como texto
- [x] **S4** `stack_status/docker.py`: `http_get_limited(sock, path, *, timeout, max_bytes)` con plazo global comprobado en cada `recv` y ventana de los últimos 2 MiB sin acumular el cuerpo; devuelve `(body, truncated)`. Una trama final incompleta se descarta
- [x] **S5** `stack_status/logs.py`: `read_logs(sock, service, *, tail, max_bytes)` elige el contenedor con `choose_container`, pide al demonio `stdout=1&stderr=1&timestamps=1&follow=0&tail=N`, redacta cada línea tapando el secreto salvo el tramo que es el nombre del contenedor, del servicio o del proyecto, y arma `ContainerLogReport`
- [x] **S6** `stack_status/main.py`: `GET /stack/{service}/logs?tail=N` (`N` en 1–5000, 2000 por defecto) sobre `LOGGABLE_SERVICES` (hoy igual a `RESTARTABLE_SERVICES`, nombre aparte); fuera de la lista, `404` sin hablar con el demonio; sin contenedor, `404`; Docker sin contestar, `502`. `/containers/{id}/logs` no es esta ruta: es la llamada al demonio
- [x] **S7** Tests: tramas separadas y una trama partida en dos lecturas, secreto que es subcadena del nombre del contenedor sale `•••` fuera de ese nombre y el nombre se queda, TTY plano, `tail` inválido no llega al demonio, corte a 2 MiB a mitad de cabecera marca `truncated` y el resto sigue alineado

## Bloque W: `web` reenvía al operador

Checkpoint: `uv run pytest tests/test_stack_status.py` en verde.

- [x] **W1** `web/stack.py`: `ask_container_log(url, service, *, tail)` llama a `GET /stack/{service}/logs` con cliente de 15 s y respuesta tipada (`ContainerLogReport`); `404` y `502` como el reinicio
- [x] **W2** `web/stack.py`: `GET /api/stack/{service}/logs` con `require_operador`; lector `403`; sin `stack-status`, `502`; sin ruta en el panel, `404`
- [x] **W3** Tests: operador `200` con el cuerpo validado, lector `403`, servicio fuera de la lista `404` sin llamar, `stack-status` caído `502`

## Bloque E: el escritorio

Checkpoint: `npm run typecheck && npm test` en `escritorio/` en verde.

- [x] **E1** El panel guarda su propia lectura (`loading`, `error`, `report`). No se crea `containerLog/store.ts`
- [x] **E2** `workspace/containerLog.ts`: `openContainerLog(api, service, referencePanel)` con id `container-log:<service>` y `params.nonce`. Si ya existe, la activa y sube `nonce`. Si no, dentro del grupo de `stack-log`, del de otra `container-log:*` o debajo de la ficha
- [x] **E3** `workspace/registry.tsx`: componente `containerLog` y `PanelParams` con `{ panel: 'containerLog'; service: string; nonce: number }`
- [x] **E4** `panels/ContainerLogPanel.tsx`: lee al montar y cuando cambia `nonce`, y descarta la respuesta si `nonce` ya es otro. **Recargar** vuelve a pedir con el mismo `nonce`. Barra con **Recargar**, **Seguir el final** (marcada) y **Copiar**; aviso si `truncated`; servicio fuera de la lista lo dice y no llama; modo ejemplo con líneas falsas
- [x] **E5** `panels/ServersSection.tsx`: botón **Logs** con la misma guarda que **Reiniciar** (`canRestart` → `canReadLogs`, sobre `LOGGABLE_SERVICES`), al lado, y lo conecta con `openContainerLog` pasando el panel de la ficha
- [x] **E6** `styles/global.css`: `.stack-log__line--stderr` y el hueco del aviso de corte, reutilizando `.stack-log`
- [x] **E7** Tests: el botón solo con operador y para la lista blanca; `Logs` abre con `within`/`below` según haya pestañas; pulsarlo otra vez sube `nonce` y relee sin duplicar; el panel pinta hora, texto y color de stderr; `truncated` avisa; el ejemplo no llama al API

## Bloque D: documentos

Checkpoint: `make docs-check` y `make ci` en verde.

- [x] **D1** `docs/adr/0060-log-de-cada-contenedor.md` (ya escrito como `Propuesto`) y su fila en `docs/adr/README.md`: acota ADR-0051 1, ADR-0052 2 y el no-objetivo de la 052; pasa a `Aceptado` al implementar
- [x] **D2** `docs/operacion.md` §1 (qué lee cada fila de Servidores), §5 (`GET /api/stack/{service}/logs`) y §7 (diagnóstico de un servicio que falla)
- [x] **D3** `docs/arquitectura.md`: el verbo nuevo de `stack-status` y el panel `containerLog`
- [x] **D4** `docs/desarrollo.md` §2: `test_stack_logs` y los tests del escritorio
- [x] **D5** `CONTEXT.md`: «Log de un contenedor»
- [x] **D6** `docs/iniciativas/README.md`: estado de la 057 con su plan
- [x] **D7** Si al implementar cambia la ruta, la redacción por tramos o el `nonce`, enmienda la spec en el mismo commit. La enmienda de la revisión ya está

## Bloque H: humano

- [ ] **H1** *(humana)* Con el stack arrancado, **Logs** en `worker` y en `api`: dos pestañas en el grupo del arranque, ninguna otra se cierra, y un reinicio se cuenta solo con pulsar **Recargar**
- [ ] **H2** *(humana)* Con el escritorio en pie, `docker compose stop worker` y **Logs** de `worker`: se leen las últimas líneas. `make down` no vale: no usa `S`, para también `web` y borra el contenedor, y con él el log
