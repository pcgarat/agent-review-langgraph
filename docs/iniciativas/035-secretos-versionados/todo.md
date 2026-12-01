Última modificación: 2026-12-01 | Creado: 2026-12-01

# Todo: los secretos viven en el repo, cifrados

## Bloque A — terreno y sops

- [ ] **SV1** Instalar `sops` y `age`; anotar versiones y cómo instalarlos en
      `operacion.md` §1
- [ ] **SV2** Reproducir §5 de la spec sobre una copia de `.env.example`: cifrado
      selectivo, *round-trip* con comentarios, espacios y `#` en el valor, `sops
      edit`, y el caso de una clave añadida a mano a un fichero ya cifrado
- [ ] **SV3** Generar la llave de age de desarrollo, guardarla fuera del repo con
      `0600` y documentar `SOPS_AGE_KEY_FILE`

Checkpoint: el comportamiento verificado coincide con lo que la spec supone; si no,
se enmienda la spec antes de seguir.

## Bloque B — mecanismo

- [ ] **SV4** `.sops.yaml`: clave pública, `creation_rule` para
      `secrets/[^/]+\.env$` y `encrypted_regex` con los 21 `Secret` más las tres
      excepciones de D14
- [ ] **SV5** `secrets/dev.env` creado con los valores reales de desarrollo y
      cifrado en sitio (no con los `change-me` de la plantilla)
- [ ] **SV6** `config/envs.yaml` con la entrada `dev`; `scripts/env.py` la lee y un
      entorno desconocido falla nombrando los válidos
- [ ] **SV7** `scripts/env.py materialize`: descifra a `.env` con `tempfile` +
      `os.replace` y `0600`, y falla nombrando la dependencia que falta
- [ ] **SV8** `scripts/env.py check`: invariante 2 derivando de
      `Settings.model_fields` + `_SECRETOS_EXTRA`; nombra el campo que falta
- [ ] **SV9** `tests/test_env_secrets.py`: el invariante 2 sin llave, más el caso
      «campo nuevo sin clasificar → rojo» y «`ENC[` en un nombre fuera del conjunto →
      rojo»
- [ ] **SV10** `secrets/` en `.dockerignore`; `.gitignore` sigue ignorando `.env`

Checkpoint: `make env` materializa `.env` y `env-check` está en verde sin la llave.

## Bloque C — rampa de arranque

- [ ] **SV11** `make env`, `make env-edit` y `make env-check`; `up`, `panel`,
      `claude` y `panel-claude` dependen de `env`, no de `ensure-dev-secrets`
- [ ] **SV12** Retirar `scripts/ensure_dev_secrets.py`, su test y el target
      `ensure-dev-secrets` del `Makefile` y de `.PHONY`
- [ ] **SV13** `bootstrap-env.sh` reducido a comprobar dependencias y llave;
      `make twg-credentials` escribe el token en `secrets/dev.env` y recifra
- [ ] **SV14** `git rm .env.example` y ninguna referencia apunta a él

Checkpoint: en un directorio limpio, `git clone` + llave + `make up` arranca sin pedir
valores; `make twg-credentials` no deja el token en `.env`.

## Bloque D — docs y cierre

- [ ] **SV15** ADR nuevo (SOPS + age, regex derivado de `Settings` y verificado en
      CI, llave fuera); ADR-0013 anota la sustitución en sus Consecuencias
- [ ] **SV16** `operacion.md`: §1 dependencias, §2 variables, §3 flujo de secretos
      (materializar, editar, rotar) y la nota de que `.env` es efímero
- [ ] **SV17** `desarrollo.md` §2: qué zona de tests cubre los invariantes
- [ ] **SV18** `CONTEXT.md` si aparece algún término nuevo («materializar», «fichero
      de entorno versionado»)
- [ ] **SV19** Comprobar el criterio de hecho completo en un directorio limpio
- [ ] **SV20** `make ci` y `make docs-check` en verde; spec a `implementada`; índice
      al día

Checkpoint: `make ci` en verde y documentos vivos al día.
