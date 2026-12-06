Última modificación: 2026-12-06 | Creado: 2026-12-01

# Todo: los secretos viven en el repo, cifrados

## Bloque A — terreno y sops

- [x] **SV1** Instalar `sops` y `age`; anotar versiones y cómo instalarlos en
      `operacion.md` §1
- [x] **SV2** Reproducir §5 de la spec sobre una copia de `.env.example`: cifrado
      selectivo, *round-trip* con comentarios, espacios y `#` en el valor, `sops
      edit`, y el caso de una clave añadida a mano a un fichero ya cifrado
- [x] **SV3** Generar la llave de age de desarrollo, guardarla fuera del repo con
      `0600` y documentar `SOPS_AGE_KEY_FILE`

Checkpoint: el comportamiento verificado coincide con lo que la spec supone; si no,
se enmienda la spec antes de seguir.

## Bloque B — mecanismo

- [x] **SV4** `.sops.yaml`: clave pública, `creation_rule` para
      `secrets/[^/]+\.env$` y `encrypted_regex` con los 21 `Secret` más las cuatro
      excepciones de D14 y D15 (`POSTGRES_PASSWORD`, `ENVIRONMENT`, `VCS_PROVIDER`,
      `NAN_API_KEY`)
- [x] **SV5** `secrets/dev.env` creado con los valores reales de desarrollo y
      cifrado en sitio (no con los `change-me` de la plantilla)
- [x] **SV6** `config/envs.yaml` con la entrada `dev`; `scripts/env.py` la lee y un
      entorno desconocido falla nombrando los válidos
- [x] **SV7** `scripts/env.py materialize`: descifra a `.env` con `tempfile` +
      `os.replace` y `0600`, y falla nombrando la dependencia que falta
- [x] **SV8** `scripts/env.py check`: invariante 2 derivando de
      `Settings.model_fields` + `SECRETOS_EXTRA`, con partición completa de las claves
      (una desconocida falla), vacío admitido y sin contar los metadatos `sops_*`
- [x] **SV9** `tests/test_env_secrets.py`: el invariante 2 sin llave, más el caso
      «campo nuevo sin clasificar → rojo», «`ENC[` en un nombre legible → rojo»,
      «secreto en claro → rojo», «vacío → legítimo» y «clave repetida → rojo»
- [x] **SV10** `secrets/` en `.dockerignore`; `.gitignore` sigue ignorando `.env`

Checkpoint: `make env` materializa `.env` y `env-check` está en verde sin la llave.

## Bloque C — rampa de arranque

- [x] **SV11** `make env`, `make env-edit` y `make env-check`; `up`, `panel`,
      `claude` y `panel-claude` dependen de `env`, no de `ensure-dev-secrets`
- [x] **SV12** Retirar `scripts/ensure_dev_secrets.py`, su test y el target
      `ensure-dev-secrets` del `Makefile` y de `.PHONY`
- [x] **SV13** `bootstrap-env.sh` reducido a comprobar dependencias y llave;
      `make twg-credentials` escribe el token en `secrets/dev.env` y recifra (modo
      `env.py set`: descifra en memoria, recifra por stdin y valida)
- [x] **SV14** `git rm .env.example` y ninguna referencia apunta a él

Checkpoint: en un directorio limpio, `git clone` + llave + `make up` arranca sin pedir
valores; `make twg-credentials` no deja el token en `.env`.

## Bloque D — docs y cierre

- [x] **SV15** ADR nuevo (SOPS + age, regex derivado de `Settings` y verificado en
      CI, llave fuera); ADR-0013 anota la sustitución en sus Consecuencias
- [x] **SV16** `operacion.md`: §1 dependencias, §2 variables, §3 flujo de secretos
      (materializar, editar, rotar) y la nota de que `.env` es efímero; también
      `secrets/README.md` (la llave es lo único fuera del repo)
- [x] **SV17** `desarrollo.md` §2: qué zona de tests cubre los invariantes
- [x] **SV18** `CONTEXT.md` si aparece algún término nuevo («materializar», «fichero
      de entorno versionado»)
- [x] **SV19** Comprobar el criterio de hecho completo en un directorio limpio
- [x] **SV20** `make ci` y `make docs-check` en verde; spec a `implementada`; índice
      al día

Checkpoint: `make ci` en verde y documentos vivos al día.

## Bloque 5 — Revisión de código (2026-12-01)

- [x] **SV21** `sync-twg-credentials.sh`: una clave sin valor en twg no se escribe
      (no vacía `TWG_USER` versionado) y el script sale con 0 aunque falte `site=`
- [x] **SV22** `bootstrap-env.sh`: la llave que falta cuenta como dependencia
      obligatoria y se buscan las mismas rutas que en `scripts/env.py`
- [x] **SV23** `make env-check` compara el `encrypted_regex` guardado en cada
      fichero con el de `.sops.yaml`; `make env-reencrypt` recifra y `make env-edit`
      no abre el editor si difieren. Procedimiento de añadir un secreto corregido
      (spec §4.6, `operacion.md` §3, `secrets/README.md`, ADR-0039)
- [x] **SV24** Invariante 5 sobre el registro: dos entornos no comparten compose;
      enmienda fechada en spec §4.5
- [x] **SV25** Tests de `materialize` (0600, sin restos si sops falla), de `_aplicar`
      y de la rama de fallo de `check`
- [x] **SV26** Ruta de la llave unificada en `keys.txt` (`.sops.yaml`, ADR-0039) y
      `operacion.md` sin el autorrelleno retirado de `.env`

- [x] **SV27** `make env-check` rechaza un secreto con valor en una línea comentada
      (sops no cifra comentarios), también en el modo `set`
- [x] **SV28** Riesgos residuales de la revisión: `DATABASE_URL` cifrada (recifrado
      con `make env-reencrypt`, plano idéntico); `check` rechaza `secrets/*.env` sin
      registrar; la llave vale por `SOPS_AGE_KEY`/`SOPS_AGE_KEY_CMD` y
      `$XDG_CONFIG_HOME`; el temporal de `.env` (`.*.tmp.*`) ignorado por git y docker

Checkpoint: `make ci` en verde.

## Notas de implementación

- **El invariante 2 cambió de forma** al verificar con sops (§5 de la spec): sops no
  cifra valores vacíos, `sops edit` añade en claro una clave que no esté en el regex, y
  el *round-trip* pierde las líneas en blanco. La spec recoge las tres correcciones.
- **`sops edit` no basta como guarda**: `make env-edit` ejecuta `check` después, para
  frenar en la máquina y no en el PR.
- **Cuatro excepciones, no tres**: `NAN_API_KEY` la lee `nan-gateway` y no es campo de
  `Settings` (D15). Su valor no se versiona: es la key quemada de P7.
- **Los tests que leían `.env.example` como plantilla** (`test_conftest`,
  `test_compose`, `test_teams_bot_settings`, `test_api`) pasan a leer
  `secrets/dev.env`, cuyos nombres no están cifrados.
- **`secrets/README.md` es una excepción de la regla de documentación**: la llave es lo
  único que no vive en el repo y hay que explicarlo donde se echa de menos.
