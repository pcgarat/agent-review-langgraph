Última modificación: 2026-12-03 | Creado: 2026-12-03

# Todo: arranque en una orden, con credenciales comprobadas y estado que sobrevive

## Bloque A — origen de cada secreto

- [x] **AR1** `Secret.origin` (`tercero` | `interno`), obligatorio; todos los campos de `Settings` declarados
- [x] **AR2** Origen en `SECRETOS_EXTRA` de `scripts/env.py`; motivo de `NAN_API_KEY` reescrito

Checkpoint: un `Secret` sin `origin` no importa; `make env-check` en verde.

## Bloque B — persistencia y reset

- [x] **AR3** Redis con volumen `redis_data` y `appendonly yes`; copia única del volumen anónimo
- [x] **AR4** Alinear `POSTGRES_PASSWORD` con `ALTER ROLE` cuando `pg_data` ya existe y la rechaza
- [x] **AR5** `make reset`: confirmación, `TRUNCATE` de checkpoints, Redis salvo `CONSERVAR_REDIS`, vaciar `claude_artifacts` y `claude_checkout`; test de lo que se conserva
- [x] **AR6** `make down` sin `-v` comprobado por test

Checkpoint: dial y pausa sobreviven a `down` + `up`; el reset conserva dial, sesión y canal de Teams.

## Bloque C — Compose sin perfiles

- [x] **AR7** Quitar `profiles` de `web`, `claude-runner` y los tres servicios del gateway; `tests/test_compose.py` lo afirma

Checkpoint: `docker compose up -d` levanta `web` y `claude-runner`.

## Bloque D — credenciales

- [x] **AR8** `scripts/credenciales.py`: pruebas de terceros sin stack, extraídas de `status.py`, más `NAN_API_KEY`
- [x] **AR9** `scripts/up.py`: genera secretos internos que faltan y los guarda cifrados
- [x] **AR10** `scripts/up.py`: prueba los de terceros; con TTY pide, prueba y guarda; sin TTY sale con 1 y lista; «saltar» se apunta en el resumen
- [x] **AR11** Comprobar que el worker arranca con una clave LLM rechazada; si no, el sondeo pasa a aviso. *No arrancaba (`validate_models`); el 401/403 pasa a aviso. Anunciar el motor `llm` como no disponible es de 036 (D4)*

Checkpoint: `GITHUB_TOKEN` inválido → se pide, se guarda cifrado y se avisa del diff; sin TTY → error con la lista.

## Bloque E — sesión de Claude

- [x] **AR12** `CLAUDE_SESSION_TTL_S` a `0` (sin caducidad); `write_session` y `session_active` lo aceptan
- [x] **AR13** `POST /session/check` en `claude-runner` (un turno, prompt trivial, `{valid, detail}`)
- [x] **AR14** `python -m agent_review.claude_session write` (token por stdin)
- [x] **AR15** `POST /run` sin motivo clasificado repite la comprobación; si falla, borra la sesión y responde `session`
- [x] **AR16** El panel comprueba el token al guardarlo y rechaza uno que no pase

Checkpoint: sesión sin caducidad activa; token inválido → `valid: false` y `session`.

## Bloque F — `make up` y Makefile

- [x] **AR17** `up.py up`: dependencias, entorno, credenciales, AppArmor, Postgres, Redis, `compose up --build -d`, espera de salud, sesión de Claude y resumen
- [x] **AR18** `Makefile`: `up` y `reset` por `up.py`; `help` (seis) y `help-all`; `eval` con variables; fuera `panel`, `claude`, `panel-claude`, `bootstrap` y `eval-*`

Checkpoint: `make help` enseña seis órdenes; `make up` sin `.env` deja todo sano.

## Bloque G — docs y cierre

- [x] **AR19** ADR nuevo «el sistema arranca entero»; ADR-0020, 0028 y 0037 marcados; corrección en ADR-0022 (`origin`); índice de ADR
- [x] **AR20** `README.md`, `docs/operacion.md` §1–3 y §5, `docs/desarrollo.md` §1, `docs/arquitectura.md` §5
- [x] **AR21** Spec a `implementada`; índice de iniciativas y `docs/arquitectura.md` §6; 015 P7 si se renovó `NAN_API_KEY`
- [ ] **AR22** *(humana)* En una máquina limpia con la llave de age: `make up`, renovar un token caducado, `make reset` y comprobar que se conserva la configuración

Checkpoint: `make ci` en verde.
