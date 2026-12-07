Última modificación: 2026-12-07 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

| # | Iniciativa | Spec | Estado | Depende de / lo que queda |
|---|---|---|---|---|
| 024 | [Contexto conversacional del bucle](024-contexto-conversacional-del-bucle/spec.md) | aprobada | 🟠 El puerto pasa a mensajes. La medida de caché ya está; partir la review en fases quedó cerrado · [plan](024-contexto-conversacional-del-bucle/plan.md) · [todo](024-contexto-conversacional-del-bucle/todo.md) | S1–S5 hechas · queda el bloque A (A1–A6) · B cerrado el 2026-12-06 |
| 034 | [Cada paso dice cuántos hallazgos entraron, salieron y por qué](034-cifras-de-cada-paso/spec.md) | aprobada | 🔵 La tarjeta «Pasos» cuenta lo que devolvió la skill, lo que descartaron el contrato y L0 (con motivo), lo que quedó tras juntar y lo que se publicó · [plan](034-cifras-de-cada-paso/plan.md) · [todo](034-cifras-de-cada-paso/todo.md) | Preguntas cerradas · CF1–CF10 hechas · queda enseñarlo en la ficha de Claude y CF11 |
| 036 | [El motor y el modelo de la review se eligen desde el panel](036-motor-elegido-desde-el-panel/spec.md) | implementada | ✅ `review_engine` y los modelos en `/config`: uno por nodo con `llm` (personas, verificador, fixer) y el del CLI con `claude`; el destino de `/claude` se retira; cada review conserva motor y modelos y el panel los muestra · [plan](036-motor-elegido-desde-el-panel/plan.md) · [todo](036-motor-elegido-desde-el-panel/todo.md) | 037 hecha · ME1–ME20 y ME22–ME28 hechas ([ADR-0042](../adr/0042-motor-y-modelo-por-review.md), sustituye ADR-0028 §4 y parte de ADR-0037) · queda ME21 *(humana)*: probar con `make up` los dos motores y modelos distintos por nodo |
| 037 | [Arranque en una orden, con credenciales comprobadas y estado que sobrevive](037-arranque-en-una-orden/spec.md) | implementada | ✅ `make up` única orden: prueba y pide credenciales, genera las internas, quita los perfiles `panel` y `claude`, Redis persistente, `make reset` que conserva la configuración, sesión de Claude sin caducidad ciega y `Makefile` agrupado · [plan](037-arranque-en-una-orden/plan.md) · [todo](037-arranque-en-una-orden/todo.md) | Sin dependencias · va antes que 036 · preguntas cerradas · AR1–AR21 hechas ([ADR-0041](../adr/0041-el-sistema-arranca-entero.md)) · queda AR22 *(humana)*: probar `make up` y `make reset` en una máquina limpia |
| 040 | [Lo que se publica en la interfaz manda sobre todo](040-la-interfaz-manda/spec.md) | aprobada | 🔵 Sin candado del despliegue; `max_autonomy` como dial; cada tramo usa lo publicado salvo motor y modelos; Operación, `autonomy.yaml`, `models.yaml` y el perfil del repo pasan a diales · [plan](040-la-interfaz-manda/plan.md) · [todo](040-la-interfaz-manda/todo.md) | 039 · preguntas cerradas · IM1–IM14 hechas ([ADR-0045](../adr/0045-lo-publicado-manda-en-cada-tramo.md), [ADR-0046](../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)) · quedan IM15–IM17 (escritorio), IM18 (cierre) e IM19 (humana) |
| 041 | [Instrucciones de cada nodo con modelo](041-instrucciones-por-nodo/spec.md) | implementada | ✅ Dial `node_prompts`: sistema y prompt por rol, fichas en Nodos y página de ayuda de cada nodo · [plan](041-instrucciones-por-nodo/plan.md) · [todo](041-instrucciones-por-nodo/todo.md) | 036 · 040 · N1–N6 hechas ([ADR-0047](../adr/0047-instrucciones-por-nodo.md)) · queda N7 *(humana)* |
| 042 | [Revisión en profundidad](042-revision-en-profundidad/spec.md) | borrador | 🟠 Una persona, un bucle: índice del cambio, diff bajo demanda, cobertura obligatoria, dos cupos (páginas y contexto) y checkpoint por turno | 024 A · enmienda el payload de 041 · recoge la apertura, el cupo y el alcance de [048](archivo/048-lente-sobre-el-cambio-entero/spec.md) (enmienda 2026-12-06) · sin plan hasta que se apruebe la spec |
| 045 | [Estado de los contenedores en Servidores](045-estado-de-los-contenedores/spec.md) | implementada | ✅ Despliegue → Servidores lista cada contenedor, con el estado y qué hace. El socket no entra en `web` ([ADR-0051](../adr/0051-el-panel-no-monta-el-socket.md)) · [plan](045-estado-de-los-contenedores/plan.md) · [todo](045-estado-de-los-contenedores/todo.md) | queda C6 *(humana)*: verlo con `make up` |
| 046 | [Reinicio de un servicio](046-reinicio-de-un-servicio/spec.md) | implementada | ✅ El operador reinicia, con confirmación, API, worker, arreglos, sandbox, runner de Claude y Teams desde Despliegue → Servidores. Lo hace `stack-status` ([ADR-0052](../adr/0052-reinicio-de-un-servicio.md)) · [plan](046-reinicio-de-un-servicio/plan.md) · [todo](046-reinicio-de-un-servicio/todo.md) | 045 · queda R4 *(humana)*: pulsar Reiniciar con el stack levantado |
| 047 | [Credenciales que caducan, en el escritorio](047-credenciales-que-caducan/spec.md) | implementada | ✅ Despliegue → Credenciales sustituye la sesión de Claude y `TWG_BBC_TOKEN` sin reiniciar y sin guardarlos en Postgres ([ADR-0054](../adr/0054-el-token-de-twg-se-sustituye-en-caliente.md)) · [plan](047-credenciales-que-caducan/plan.md) · [todo](047-credenciales-que-caducan/todo.md) | queda CR9 *(humana)*: probarlo con `make up` |
| 050 | [El escritorio arranca el resto del stack](050-escritorio-arranca-el-stack/spec.md) | implementada | ✅ `make up` levanta el escritorio; el perfil `stack` se arranca desde Arranque y sus secretos viven en `data/stack.env` ([ADR-0056](../adr/0056-el-escritorio-arranca-el-resto.md)) · [plan](050-escritorio-arranca-el-stack/plan.md) · [todo](050-escritorio-arranca-el-stack/todo.md) | 045 · 046 · queda A8 *(humana)*: `make up`, guardar una clave y arrancar el resto |
| 051 | [Arrancar sin sudo](051-arranque-sin-sudo/spec.md) | implementada | ✅ El perfil AppArmor de `claude-runner` se instala y carga desde un contenedor con `MAC_ADMIN`; `data/stack.env` no se crea como carpeta de root; `data/` se crea si falta y no da error; `make permisos` devuelve lo que es de root · [plan](051-arranque-sin-sudo/plan.md) · [todo](051-arranque-sin-sudo/todo.md) | 050 · SS1–SS11 hechas ([ADR-0057](../adr/0057-apparmor-sin-sudo.md) sustituye el punto 3 de [ADR-0040](../adr/0040-perfil-apparmor-del-runner.md)) · queda SS12 *(humana)*: `make up` sin el perfil instalado |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **052** (la 049 está abierta en su rama). La Fase 4 (autonomía por política, Jira, memoria,
métricas) está esbozada en la [spec de 001 §13](archivo/001-diseno-base/spec.md) y
aún no tiene iniciativa.
