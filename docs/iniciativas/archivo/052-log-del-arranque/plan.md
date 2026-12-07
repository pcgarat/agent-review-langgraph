Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: log del arranque del perfil `stack`

## Overview

El arranque ya corre en `stack-status` (`stack_launch.launch_profile`). El log
se escribe ahí mismo, en un objeto en memoria, y se lee con un `GET` que `web`
reenvía. El escritorio lo pide cada segundo mientras dura el arranque y lo pinta
en un panel de Dockview. [Spec](spec.md), [ADR-0058](../../../adr/0058-log-del-arranque.md).

## Decisiones de implementación

- `LaunchLog` (en `stack_launch.py`) con un `threading.Lock`. `begin()`/`end()`
  marcan el arranque y sirven de cerrojo para el `409`.
- `config` y `version` siguen con `subprocess.run`. `up` usa `Popen` con
  `stderr=STDOUT` y un `threading.Timer` que lo mata a los 300 s.
- La redacción se aplica en `LaunchLog.add`, no al leer, para que nada sin
  redactar quede en memoria.
- En el escritorio, un almacén de módulo (`stackLog/store.ts`, con
  `useSyncExternalStore`) que comparten `StackSection` (escribe la petición y la
  respuesta) y `StackLogPanel` (sondea y pinta).

## Orden y dependencias

1. `Dockerfile`: `docker-cli` en `stack-status` y `sandbox-runner`. No depende de nada.
2. `stack_launch.py` y `stack_status/main.py` con sus tests.
3. `web/stack.py`: el `GET` y el `409`.
4. El escritorio: almacén, panel, botón y registro.
5. Los documentos vivos y el ADR.

## Checkpoints

- Tras 2–3: `uv run pytest tests/test_stack_file.py tests/test_stack_status.py`.
- Tras 4: `npm test` y `npm run typecheck` en `escritorio/`.
- Al final: `make ci`, y un arranque real desde el escritorio con la imagen nueva.

## Riesgos

- El orden entre las líneas del escritorio y las del servidor depende de los
  dos relojes. El escritorio estima el desfase con el `now` de cada respuesta y
  escribe sus líneas en el reloj de `stack-status`; el error es la mitad del
  tiempo de ida y vuelta.
