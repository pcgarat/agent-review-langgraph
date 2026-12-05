Última modificación: 2026-12-05 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

| # | Iniciativa | Spec | Estado | Depende de / lo que queda |
|---|---|---|---|---|
| 010 | [Personas deterministas de wiring y configuración](010-personas-de-wiring/spec.md) | aprobada | 🔵 Vía de recall | Fase 1 (gate de CI) sin dependencias; fase 2 (persona), 007 · solo Q4 abierta (Q1–Q3 y Q5 resueltas) · ninguna tarea empezada |
| 014 | [Revisor con herramientas de lectura](014-revisor-con-herramientas/spec.md) | aprobada | 🔵 Las personas LLM leen ficheros y hacen `grep` mientras revisan · [plan](014-revisor-con-herramientas/plan.md) · [todo](014-revisor-con-herramientas/todo.md) | 008 (012, 016 y 017 hechas) · RH1–RH10 hechas; RH11 espera a la corrida de 023 M1 y RH12 es el cierre de docs |
| 015 | [Puesta en marcha real](015-puesta-en-marcha-real/spec.md) | borrador | 🟠 Smokes, pendientes humanos y endurecimiento de `production` | Sin dependencias de código · reúne los pendientes de 001–005 y 013 · **P7 primero** |
| 018 | [Trazas de la review](018-trazas-de-la-review/spec.md) | borrador | 🟠 Recorrido visible de una petición (D14); Langfuse v3 self-hosted | Sin dependencias · 5 preguntas abiertas · comparte la lectura del `usage` con 017 |
| 023 | [Eficacia del bucle de lectura](023-eficacia-del-bucle-de-lectura/spec.md) | aprobada | 🟠 Que `grep`, `read_file` y `list_dir` de 014 sirvan de verdad: dialecto portable único, contrato de lectura con metadatos, `forwarding` a las cuatro superficies, corte con tamaño real, `outline`, estado y `Reading` por review · [plan](023-eficacia-del-bucle-de-lectura/plan.md) · [todo](023-eficacia-del-bucle-de-lectura/todo.md) | 014 (medida) · 024 (S y colocación del bloque) · K1 y K2 cerrados (G1, R1, L1, P1, S1 y C1 hechas); K0 pendiente de T2/C0c (regrabación *live*) y K3 de M1 (informe por configuración) |
| 024 | [Contexto conversacional del bucle](024-contexto-conversacional-del-bucle/spec.md) | aprobada | 🟠 El bucle pasa a mensajes y se mide `cached_tokens` antes de decidir si la review se parte en fases (`plan`/`read`/`review`) · [plan](024-contexto-conversacional-del-bucle/plan.md) · [todo](024-contexto-conversacional-del-bucle/todo.md) | 023 (K0 y K3) · S1–S5 (medida) van antes de las corridas *live* de 023 · A tras K3 · B solo con número · S–D pendientes |
| 031 | [Progreso en vivo del panel](031-progreso-en-vivo-del-panel/spec.md) | borrador | 🟠 Panel que se refresca solo, diagrama de pasos en la ficha, panel en vivo maximizable y tiempo en «En vuelo» | 029 · 030 · 3 preguntas abiertas |
| 034 | [Cada paso dice cuántos hallazgos entraron, salieron y por qué](034-cifras-de-cada-paso/spec.md) | aprobada | 🔵 La tarjeta «Pasos» cuenta lo que devolvió la skill, lo que descartaron el contrato y L0 (con motivo), lo que quedó tras juntar y lo que se publicó · [plan](034-cifras-de-cada-paso/plan.md) · [todo](034-cifras-de-cada-paso/todo.md) | Concreta V6 de 031 · preguntas cerradas |
| 035 | [Los secretos viven en el repo, cifrados](035-secretos-versionados/spec.md) | implementada | ✅ SOPS + age: `secrets/dev.env` versionado y cifrado en sitio; la lista de secretos se deriva de `Settings` y la comprueba el CI; `.env.example` y `ensure_dev_secrets.py` retirados · [plan](035-secretos-versionados/plan.md) · [todo](035-secretos-versionados/todo.md) | Sin dependencias de código · compose de producción y `prod` fuera de alcance · SV1–SV20 cerradas |
| 036 | [El motor y el modelo de la review se eligen desde el panel](036-motor-elegido-desde-el-panel/spec.md) | implementada | ✅ `review_engine` y los modelos en `/config`: uno por nodo con `llm` (personas, verificador, fixer) y el del CLI con `claude`; el destino de `/claude` se retira; cada review conserva motor y modelos y el panel los muestra · [plan](036-motor-elegido-desde-el-panel/plan.md) · [todo](036-motor-elegido-desde-el-panel/todo.md) | 037 hecha · ME1–ME20 y ME22–ME28 hechas ([ADR-0042](../adr/0042-motor-y-modelo-por-review.md), sustituye ADR-0028 §4 y parte de ADR-0037) · queda ME21 *(humana)*: probar con `make up` los dos motores y modelos distintos por nodo |
| 037 | [Arranque en una orden, con credenciales comprobadas y estado que sobrevive](037-arranque-en-una-orden/spec.md) | implementada | ✅ `make up` única orden: prueba y pide credenciales, genera las internas, quita los perfiles `panel` y `claude`, Redis persistente, `make reset` que conserva la configuración, sesión de Claude sin caducidad ciega y `Makefile` agrupado · [plan](037-arranque-en-una-orden/plan.md) · [todo](037-arranque-en-una-orden/todo.md) | Sin dependencias · va antes que 036 · preguntas cerradas · AR1–AR21 hechas ([ADR-0041](../adr/0041-el-sistema-arranca-entero.md)) · queda AR22 *(humana)*: probar `make up` y `make reset` en una máquina limpia |
| 038 | [Escritorio de configuración](038-escritorio-de-configuracion/spec.md) | aprobada | 🔵 Cliente aparte en `escritorio/`: publica los mismos diales, con nombre y explicación al lado del control. No sustituye al panel · [plan](038-escritorio-de-configuracion/plan.md) · [todo](038-escritorio-de-configuracion/todo.md) | E1–E6 hechas. Quedan E7 (qué ajustes de arranque pueden ser diales) y E8 (si `web` lo sirve) |
| 039 | [Los diales viven solo en la base de datos](039-diales-solo-en-base-de-datos/spec.md) | implementada | ✅ Los 32 diales y `CLAUDE_UPSTREAM` salen del entorno; Postgres guarda el documento completo, la migración `0002` lo siembra con lo publicado y el `.env` de hoy, y el escritorio ofrece «Restaurar» (a lo publicado) y «Valor de fábrica» · [plan](039-diales-solo-en-base-de-datos/plan.md) · [todo](039-diales-solo-en-base-de-datos/todo.md) | 038 · DB1–DB10 hechas ([ADR-0044](../adr/0044-los-diales-viven-en-la-base-de-datos.md)) · sin pendientes: lista para archivar |
| 040 | [Lo que se publica en la interfaz manda sobre todo](040-la-interfaz-manda/spec.md) | aprobada | 🔵 Sin candado del despliegue; `max_autonomy` como dial; cada tramo usa lo publicado salvo motor y modelos; Operación, `autonomy.yaml`, `models.yaml` y el perfil del repo pasan a diales · [plan](040-la-interfaz-manda/plan.md) · [todo](040-la-interfaz-manda/todo.md) | 039 · preguntas cerradas · IM1–IM14 hechas ([ADR-0045](../adr/0045-lo-publicado-manda-en-cada-tramo.md), [ADR-0046](../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)) · quedan IM15–IM17 (escritorio), IM18 (cierre) e IM19 (humana) |
| 041 | [Instrucciones de cada nodo con modelo](041-instrucciones-por-nodo/spec.md) | implementada | ✅ Dial `node_prompts`: sistema y prompt por rol, fichas en Nodos y página de ayuda de cada nodo · [plan](041-instrucciones-por-nodo/plan.md) · [todo](041-instrucciones-por-nodo/todo.md) | 036 · 040 · N1–N6 hechas ([ADR-0047](../adr/0047-instrucciones-por-nodo.md)) · queda N7 *(humana)* |
| 042 | [Revisión en profundidad](042-revision-en-profundidad/spec.md) | borrador | 🟠 Una persona, un bucle: índice del cambio, diff bajo demanda y checkpoint por turno | 014 · 024 A · enmienda el payload de 041 · sin plan hasta que se apruebe la spec |

## Pendientes humanos o externos

Viven en un solo sitio: [015 §3.1](015-puesta-en-marcha-real/spec.md). El más urgente
es **P7**: rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.

Siguiente número libre: **043**. La Fase 4 (autonomía por política, Jira, memoria,
métricas) está esbozada en la [spec de 001 §13](archivo/001-diseno-base/spec.md) y
aún no tiene iniciativa.
