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

Esa es la ruta por defecto de sops: **basta con dejarla ahí, sin exportar nada**.
Si ya tienes una llave en otra ruta, `export SOPS_AGE_KEY_FILE=...` y se usa esa.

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
```

- **`.env` no se toca.** Es efímero: `make env` lo reescribe.
- **No se edita este fichero a mano.** `sops edit` es el único camino: añadir una
  línea con `echo >>` rompe la MAC y el descifrado entero.
- **Añadir una clave**: primero en `Settings` (con `Secret` si lo es), luego a
  `encrypted_regex` de `.sops.yaml`, y después `make env-edit`. Si falta el regex,
  `make env-check` lo dice; `make env-edit` lo dice antes de que hagas el commit.
- **Rotar un valor** es `make env-edit`. Un valor, un momento: todas las máquinas
  descifran el mismo fichero.

## Qué es un secreto aquí

La lista se deriva de `src/agent_review/settings.py`: los campos con `Secret` más las
excepciones nombradas en `scripts/env.py` (con su motivo al lado). Todo lo demás es
legible. Una clave nueva sin clasificar pone el CI en rojo; no hay una tercera vía.

`NAN_API_KEY` no se versiona a propósito: su valor actual es la key quemada de P7 y
cifrarla no la desexpone. Si está vacía, `nan-gateway` cae a `LLM_API_KEY`.
