# ADR-0039 — Los secretos viven en el repo, cifrados con SOPS y age

- **Estado:** Aceptado
- **Fecha:** 2026-12-01

## Contexto

[ADR-0013](0013-secretos-por-entorno-fail-closed.md) dejó `.env` fuera de git y el
arranque fail-closed dentro: el proceso no arranca en producción si falta un secreto
obligatorio. Eso funciona, pero el repo no arranca solo. Cada máquina empieza con una
sesión de copia-pega de tokens por un canal que nadie definió, y dos máquinas pueden
estar corriendo con valores distintos sin saberlo: `PANEL_SESSION_SECRET` y
`CLAUDE_RUNNER_TOKEN` los generaba `scripts/ensure_dev_secrets.py`, uno por host.
ADR-0013 dejaba abierta la puerta a un gestor de secretos «cuando haya varios
entornos u operadores».

La iniciativa 035 pidió lo contrario: **el repo es la fuente de verdad del entorno**.
El inventario y los valores viven versionados; los que son secretos, cifrados en
reposo. Lo único fuera del repo es la llave que descifra.

## Decisión

1. **SOPS + age**, con el cifrado **en sitio** de `secrets/<entorno>.env`. Los
   nombres, los comentarios y los valores no secretos se leen en el PR, así que el
   fichero versionado **es** la plantilla: no hay un `.env.example` paralelo
   (se retira).
2. **La llave privada de age no se versiona.** Vive en
   `~/.config/sops/age/keys.txt`, `0600`, la ruta por defecto de sops
   (`SOPS_AGE_KEY_FILE` solo si está en otra ruta; matiz del 2026-12-01). Las
   públicas van en `.sops.yaml`; añadir una persona es añadir su pública y
   `sops updatekeys`.
3. **El defecto es cerrado y lo sostiene un test, no el regex.** `encrypted_regex`
   es una lista explícita, porque sops no expresa «cifra todo menos estos». Lo que
   impide que un secreto nuevo se cuele es
   `tests/test_env_secrets.py`: deriva de `Settings.model_fields` el conjunto de
   campos con `Secret`, le suma las excepciones nombradas (`POSTGRES_PASSWORD`,
   `ENVIRONMENT`, `VCS_PROVIDER`, `NAN_API_KEY` y, desde el 2026-12-01,
   `DATABASE_URL`, que lleva la contraseña de Postgres en la URL) y exige una **partición completa**
   de las claves del fichero: toda clave clasificada, toda secreta cifrada o vacía,
   ninguna legible cifrada. No necesita la llave: sops cifra valores, no nombres, y
   por eso corre en `make ci`.
4. **Un solo sitio sabe descifrar**: `scripts/env.py` (`make env`, `make env-edit`,
   `make env-check`). `.env` es un artefacto efímero, ignorado y con `0600`;
   `make up` lo materializa antes de `compose up`.
5. **`prod` no se versiona todavía.** Sin un compose de producción y sin valores
   reales, su fichero solo podría rellenarse copiando los de `dev`. Nace en la
   iniciativa del despliegue, junto con `config/envs.yaml` y la decisión de si sus
   destinatarios de age son distintos (hoy no lo son).

## Consecuencias

- **Un secreto pasa a ser el mismo en todas las máquinas**, que es lo pedido y cambia
  la rotación: un valor, un momento, no una por host.
- **Perder la llave no es perder los secretos si hay copia offline**; sin copia,
  obliga a rotarlos todos, porque el ciphertext se queda en la historia de git.
- **El CI no descifra.** No levanta el stack, así que la llave no tiene consumidor
  ahí. Si algún día se hace un smoke desde CI, va a un job aparte con la llave en un
  secret de GitHub Actions, nunca al repo.
- **Ampliar `encrypted_regex` exige recifrar** (`make env-reencrypt`): `sops edit`
  usa el regex guardado en cada fichero, no el de `.sops.yaml`. `make env-check`
  falla mientras no coincidan (matiz del 2026-12-01).
- **Todo `secrets/*.env` está en `config/envs.yaml`**: un fichero sin registrar no
  lo miraría nadie, así que `make env-check` lo rechaza (matiz del 2026-12-01).
- **`sops` y `age` son dependencias nuevas del host** ([operacion.md §3](../operacion.md)):
  binarios estáticos, sin runtime.
- **Si el repo se hiciera público**, los secretos ya estarían en la historia. No es
  peor que el estado anterior, donde los tokens se copiaban por canales sin definir,
  pero conviene tenerlo escrito.
- **`NAN_API_KEY` queda fuera del fichero versionado**: su valor actual es la key
  quemada de P7 y cifrarla no la desexpone. Si está vacía, `nan-gateway` cae a
  `LLM_API_KEY`, que sí viaja cifrado. *Matiz del 2026-12-24:* la P7 se dio por
  hecha, así que la clave ya no es la quemada. Sigue fuera del fichero
  versionado; meterla sería otra decisión.
- ADR-0013 **sigue vigente** en lo esencial (solo variables de entorno, arranque
  fail-closed); lo que cambia es de dónde salen los valores. Su frase sobre un
  gestor de secretos futuro queda sustituida por este ADR.

## Alternativas descartadas

- **GPG en lugar de age.** Subclaves, anillos de confianza y una ceremonia que no
  aporta nada para una llave por persona.
- **`dotenvx`.** Cifra el fichero entero: el PR dejaría de mostrar el inventario y la
  documentación de cada variable, que es justo lo que se quiere conservar.
- **Un sobre cifrado junto a un `.env.example` público.** Dos ficheros para lo mismo
  se desincronizan; es la enfermedad que ADR-0022 ya combatió en el contrato de
  secretos.
- **Un gestor en red (Infisical, Vault, Doppler).** Un repo, un operador y dos
  entornos no lo piden; añade un servicio que hay que operar y del que depende el
  arranque.
- **Reescribir la historia de git.** No hay `.env` en el historial (comprobado con
  `git log --all -- .env`): no había nada que purgar.
