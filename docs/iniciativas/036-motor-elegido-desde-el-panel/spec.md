Última modificación: 2026-12-03 | Creado: 2026-12-03

# El motor de la review se elige desde el panel

> **Estado:** aprobada
>
> **Entrega objetivo:** un operador elige en `/config` si las reviews siguientes
> corren con el motor `llm` (grafo de personas) o con el motor `claude` (skill en
> `claude-runner`), sin editar el entorno ni reiniciar el worker. Cada review
> conserva el motor con el que empezó, y la ficha y la bandeja lo muestran.

---

## 1. Objetivo

Hoy el motor es `REVIEW_ENGINE`, leído al arrancar
([ADR-0028](../../adr/0028-cli-claude-fuera-del-worker.md) §4: «No hay interruptor
por PR»). Para pasar de un motor a otro hay que editar el entorno y reiniciar el
worker, y el panel usa ese mismo valor del proceso para decidir cómo pinta todas
las reviews, también las que corrieron con el otro motor.

Desde que existe el catálogo de diales
([ADR-0031](../../adr/0031-configuracion-desde-el-panel.md)), el worker ya monta el
grafo de cada review con una foto de la configuración publicada
(`prepare_review` → `build_runtime(effective, …)` en `worker/main.py`). El motor es
el único valor de ese grafo que sigue cerrado en el proceso: `run_worker` construye
`ClaudeRunner` y `ClaudeArtifactStore` solo si `settings.review_engine == "claude"`.

Se quiere:

1. Elegir el motor desde el panel, con el mismo ciclo que cualquier dial (guardar,
   historial, bloqueo por despliegue).
2. Que el cambio afecte a la **siguiente** review, no a la que está en curso ni a
   la que está en pausa.
3. Que el panel pinte cada review según el motor con el que corrió.

## 2. No-objetivos

- **No se elige el destino del CLI aquí.** Anthropic o el clúster sigue en `/claude`
  ([ADR-0037](../../adr/0037-la-skill-con-un-backend-ajeno.md)). Esa página solo
  tiene sentido cuando el motor es `claude`.
- **No se arranca `claude-runner` desde el panel.** El panel no recibe el socket de
  Docker. Si el despliegue no levanta el perfil `claude`, el motor `claude` no se
  ofrece (D4).
- **No hay tercer motor** ni se generaliza el runner (ADR-0037 §1).
- **No se cambia el *gold set*.** Sigue midiendo el motor `llm`.
- **No se migra una review de un motor a otro.** Una review en pausa termina con su
  motor.

## 3. Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | `review_engine` pasa a ser un `Dial` de la sección «Motor», con valores `llm` y `claude` (`Literal`). `REVIEW_ENGINE` del entorno sigue siendo el valor inicial. | Reutiliza el almacén, el historial, el compare-and-swap y `PANEL_CONFIG_LOCK` de ADR-0031. El catálogo ya admite `Literal` (`panel_config._coerce`). |
| D2 | El motor se fija en el hilo al empezar la review. Reanudar una pausa y **Reintentar** usan el motor del checkpoint, no el publicado. | Los dos grafos tienen estado y pausa distintos (`pause_kind=publication`, `silence_without_choice`, `discarded`). Reanudar un hilo de `claude` con el grafo `llm` lo rompería. Es la única excepción a «Reintentar vuelve a leer lo publicado» de ADR-0031. |
| D3 | El worker monta los dos motores al arrancar: registro de modelos y, si tiene `CLAUDE_RUNNER_URL` y `CLAUDE_RUNNER_TOKEN`, cliente del runner y almacén de artefactos. Elige grafo por review. | Hoy `run_worker` solo crea el runner con `REVIEW_ENGINE=claude`. Construirlo por job abriría clientes en cada review. |
| D4 | El worker anuncia en Redis qué motores puede montar. El panel solo ofrece `claude` si el worker lo anuncia y, si no, lo muestra deshabilitado con el motivo. | El panel no ve el entorno del worker ni tiene el token del runner. Sin esto, un operador podría elegir `claude` en un despliegue sin el perfil y las reviews fallarían. |
| D5 | Si una review empieza con un motor que el worker no puede montar, el job falla de forma visible (DLQ con motivo). No cae al otro motor. | Una caída silenciosa a `llm` publicaría una review que nadie pidió con ese motor. |
| D6 | El motor de cada review se guarda con sus metadatos (`ReviewMetaStore`) y viaja en la foto (`dial_snapshot`) de los dos grafos. El panel lee ese valor, no `Settings.review_engine`. | Hoy `_claude_availability` (`web/review_detail.py`) y la ficha miran el proceso del `web`. Con dos motores conviviendo, eso pinta mal las reviews del otro. |
| D7 | Un ADR nuevo sustituye el punto 4 de ADR-0028. ADR-0028 pasa a «Aceptado (punto 4 sustituido por ADR-NNNN)». | ADR-0028 decidió expresamente que el motor se lee al arrancar. |
| D8 | La elección es global: un dial que vale para las reviews del CI y para las del panel. No hay selector por lanzamiento (Q1). | Es lo mínimo que cubre el caso. Un selector en «Lanzar review» se puede añadir encima sin cambiar nada de esto. |
| D9 | Un lanzamiento del panel lleva el motor en su `pipeline_id`: `panel` con `llm`, `panel-claude` con `claude` (Q2). El `web` lee el motor publicado al encolar y lo escribe en el `ReviewRequest` (`engine`). El worker usa ese valor para un hilo nuevo; un job del CI, sin `engine`, usa el publicado. | Así el mismo commit se puede revisar con los dos motores. Fijarlo al encolar evita que un cambio del dial entre el encolado y el desencolado deje un hilo `panel-claude` corriendo con `llm`. |
| D10 | El anuncio de motores comprueba la configuración del runner (URL y token) y su `GET /healthz` cada minuto (Q3). | Solo con la configuración no se detecta el runner caído o el perfil `claude` sin levantar. |

## 4. Diseño o contrato

### 4.1 Elección y vigencia

```mermaid
sequenceDiagram
    participant Op as Operador
    participant Web as web (/config)
    participant PG as panel_config
    participant W as worker
    participant R as Redis
    W->>R: reviews:worker:engines = {llm: ok, claude: ok|motivo}
    Op->>Web: abre /config
    Web->>R: lee motores disponibles
    Web-->>Op: selector Motor (claude deshabilitado si no está)
    Op->>Web: Guardar review_engine=claude
    Web->>PG: publica (compare-and-swap)
    W->>PG: siguiente job: prepare_review
    W->>W: motor del checkpoint si el hilo existe, si no el publicado
    W->>R: meta de la review: engine=claude
```

- El selector vive en `/config`, sección «Motor», con la ayuda del `Dial`.
- `PANEL_CONFIG_LOCK=review_engine` impide cambiarlo en un despliegue concreto.
- En `/claude`, si el motor publicado es `llm`, la página avisa de que el destino
  solo se usa con el motor `claude`.

### 4.2 Anuncio de motores (D4)

- Clave `reviews:worker:engines`, escrita al arrancar y refrescada con el latido.
  Valor: por motor, `available` y, si no, `reason` (`sin CLAUDE_RUNNER_URL`,
  `sin CLAUDE_RUNNER_TOKEN`, `runner sin respuesta`). Con TTL: si el worker muere,
  el panel lo muestra como desconocido.
- `llm` está disponible si el registro de modelos se construyó.

### 4.3 Contrato de secretos

La condición `claude_engine` de `settings._FEATURES` sigue igual para el worker
(`review_engine == "claude"` del entorno): si el despliegue arranca en `llm`, el
worker no exige los secretos del runner, y `claude` simplemente no se anuncia. Si
arranca en `claude`, los exige como hoy.

### 4.4 Panel

- Ficha (`GET /api/reviews/{review_key}`): `claude` deja de depender del proceso.
  Se añade `engine` (`llm` | `claude`) leído de la meta de la review.
- Bandeja: la carta de pausa se elige por el motor de la review (`approved` es
  arreglo en `llm` y publicación en `claude`).
- Cuadro de mando e historial: una etiqueta con el motor en cada fila.

## 5. Riesgos

| Riesgo | Mitigación |
|---|---|
| Una review vieja sin motor en su meta | Se asume el `REVIEW_ENGINE` del entorno del `web`, como hoy. |
| El operador cambia a `claude` y el runner cae después | D5: el job va a la DLQ con motivo. Los aparcamientos de hoy (`session`, `gateway`, `cluster-wait`…) no cambian. |
| Mismo commit revisado con los dos motores | D9: son dos ejecuciones (`panel` y `panel-claude`) y el PR recibe dos resúmenes, como ya pasa con el CI y el panel sobre el mismo commit (ADR-0029). |
| Coste: el worker siempre construye el registro de modelos | Ya lo hace en `llm`. En un despliegue que arranca en `claude` se añade el sondeo de modelos al arranque. |

## 6. Criterios de hecho

- En `/config`, guardar `Motor = claude` hace que la siguiente review corra en
  `claude-runner` sin reiniciar nada. Volver a `llm`, igual.
- Una review en pausa termina con su motor aunque se cambie el dial entre medias;
  **Reintentar** también conserva el motor.
- Con el perfil `claude` sin levantar, `claude` aparece deshabilitado con su motivo.
- La ficha, la bandeja y el cuadro de mando pintan cada review según su motor, con
  reviews de los dos motores conviviendo.
- `PANEL_CONFIG_LOCK=review_engine` bloquea el selector.
- Tests en `tests/test_review_engine.py`, `tests/test_worker.py`,
  `tests/test_web_review_detail.py` y el frontend (`ConfigPage`, `ReviewPage`).
- Documentación: ADR nuevo, ADR-0028 marcado, `CONTEXT.md` (**Motor**: «elegido en
  el panel; cada review conserva el suyo»), `docs/operacion.md` §2 (fila de
  `REVIEW_ENGINE`) y §5 (`engine` en la ficha), `docs/arquitectura.md` §3 y §5
  (clave `reviews:worker:engines`). `make ci` en verde.

## 7. Preguntas abiertas

Ninguna. Resueltas el 2026-12-03 con las propuestas de la spec:

- **Q1. ¿Elección global o en cada lanzamiento?** Global (D8).
- **Q2. ¿Un commit ya revisado se puede volver a revisar con el otro motor?** Sí:
  el `pipeline_id` del lanzamiento lleva el motor (D9).
- **Q3. ¿Comprobar la salud del runner en el anuncio?** Sí, configuración más
  `healthz` cada minuto (D10).
