# `secrets/` — los entornos versionados, cifrados

Los valores del entorno viven aquí, en el repo y cifrados en sitio con
[SOPS](https://getsops.io/) + [age](https://age-encryption.org/) (iniciativa 035,
[ADR-0039](../docs/adr/0039-secretos-versionados-con-sops.md)). Los nombres, los
comentarios y los valores no secretos se leen; los secretos van como
`ENC[AES256_GCM,...]`. La guía de operación está en
[`docs/operacion.md` §3](../docs/operacion.md).

## La llave: lo único que no está en el repo

```
~/.config/sops/age/keys.txt      # privada, 0600, NUNCA se versiona
```

Esa es la ruta por defecto de sops: **basta con dejarla ahí, sin exportar nada**
(con `$XDG_CONFIG_HOME` definida, la ruta es `$XDG_CONFIG_HOME/sops/age/keys.txt`).
Si ya tienes una llave en otra ruta, `export SOPS_AGE_KEY_FILE=...` y se usa esa. En
CI no hace falta fichero: `SOPS_AGE_KEY` (la llave) o `SOPS_AGE_KEY_CMD`.

Sin ella no se puede descifrar ni editar. **Haz una copia offline**: perderla no
pierde los secretos si tienes copia, pero sin copia hay que rotarlos todos, porque el
cifrado se queda en la historia de git.

Si eres nuevo y necesitas la llave, pídesela a quien mantiene el repo. Cada persona
tiene la suya:

```bash
age-keygen -o ~/.config/sops/age/keys.txt   # imprime la pública (age1...)
chmod 600 ~/.config/sops/age/keys.txt
```

Su pública va en `.sops.yaml` y el fichero se recifra con `sops updatekeys
secrets/dev.env`.

## Uso diario

```bash
make env          # descifra secrets/dev.env -> .env (0600, atomico)
make env-edit     # lo edita: descifra en memoria, $EDITOR, recifra y valida
make env-check    # invariantes; no necesita la llave
make env-reencrypt  # recifra con el encrypted_regex de .sops.yaml (tras ampliarlo)
```

- **`.env` no se toca.** Es efímero: `make env` lo reescribe.
- **No se edita este fichero a mano.** `sops edit` es el único camino: añadir una
  línea con `echo >>` rompe la MAC y el descifrado entero.
- **Añadir una clave secreta**: primero en `Settings` (con `Secret`), luego a
  `encrypted_regex` de `.sops.yaml`, después `make env-reencrypt` y por último
  `make env-edit`. El recifrado hace falta porque `sops edit` usa el regex guardado
  en el fichero, no el de `.sops.yaml`: sin él, la clave nueva quedaría en claro.
  `make env-check` detecta tanto el regex que falta como el desfase, y
  `make env-edit` no abre el editor mientras haya desfase. Una clave legible solo
  necesita `Settings` y `make env-edit`.
- **Rotar un valor** es `make env-edit`. Un valor, un momento: todas las máquinas
  descifran el mismo fichero.

## Qué es un secreto aquí

La lista se deriva de `src/agent_review/settings.py`: los campos con `Secret` más las
excepciones nombradas en `scripts/env.py` (con su motivo al lado). Todo lo demás es
legible. Una clave nueva sin clasificar pone el CI en rojo; no hay una tercera vía.

`DATABASE_URL` se cifra aunque no sea `Secret`: la URL lleva la contraseña de
Postgres. Un `secrets/*.env` nuevo necesita su entrada en `config/envs.yaml`; si no,
`make env-check` lo rechaza.

**Los comentarios no se cifran.** Un secreto con valor en una línea comentada
(`# TWG_BBC_TOKEN=...`) viajaría en claro, así que `make env-check` lo rechaza. Un
`# CLAVE=` vacío, como documentación, se admite.

`NAN_API_KEY` no se versiona a propósito: su valor actual es la key quemada de P7 y
cifrarla no la desexpone. Si está vacía, `nan-gateway` cae a `LLM_API_KEY`.
