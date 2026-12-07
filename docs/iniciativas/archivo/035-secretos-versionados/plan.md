Última modificación: 2026-12-06 | Creado: 2026-12-01

# Plan: los secretos viven en el repo, cifrados

## Overview

Cuatro bloques en orden estricto: primero se comprueba que sops hace lo que la spec
supone (hoy **no está instalado en la máquina**, así que §5 de la spec es una
hipótesis), después se construye el mecanismo, luego se cambia la rampa de arranque
y por último se cierra con documentación. Spec: [spec.md](spec.md).

El orden no es negociable en el primer bloque: el resto se apoya en un
comportamiento de `sops` que hay que ver antes de escribir una línea de
`scripts/env.py`.

## Decisiones de implementación

- **`scripts/env.py` no sustituye a `bootstrap-env.sh`, lo releva.** El script bash
  de hoy hace tres cosas: copiar la plantilla, comprobar dependencias y **avisar de
  qué variables siguen vacías** (`report_var`, con su catálogo de descripciones). Con
  `.env.example` fuera, lo primero desaparece y lo tercero pierde sentido: ya no hay
  valores que rellenar a mano, los pone el descifrado. Lo que sobrevive es la
  comprobación de dependencias, y esa se muda a `make env-check` (sin llave) y a
  `make env` (con llave). Ver SV13.
- **`make twg-credentials` deja de escribir en `.env`.** Hoy copia tu sesión de
  `twg` al `.env` para que el contenedor la use. Con `.env` materializado y efímero,
  ese token se pierde en el siguiente `make env`. Pasa a escribir `TWG_BBC_TOKEN` en
  `secrets/dev.env` (requiere la llave) y a recifrar. Es una dependencia directa de
  esta iniciativa que la spec no listaba: sin resolverla, `make up` deja el worker sin
  diff y el fallo aparece en la primera review, no en el arranque. Ver SV13 y R2.
- **Las excepciones de cifrado son una constante con nombre**, `_SECRETOS_EXTRA` en
  `scripts/env.py`, con el motivo al lado de cada una (D14 de la spec). El test las
  importa de ahí; no se repiten.
- **`prueba_env.py` (nombre tentativo `tests/test_env_secrets.py`) no descifra.** Lee
  el fichero versionado como texto y comprueba nombres y prefijos `ENC[`. Es el
  invariante 2 y corre en `make ci`.
- **`materialize` escribe con `tempfile` + `os.replace`** en el mismo directorio, y
  solo después `chmod 0600`. Nunca `>` sobre `.env`.
- **`config/envs.yaml` se lee con `yaml.safe_load`**, sin modelo Pydantic: son tres
  campos y un esquema ahí sería ceremonia. Un entorno desconocido es un error que
  nombra las entradas válidas.
- **`ENV` es el nombre de la variable de shell**, no `ENTORNO`: lo usan compose y los
  scripts de hoy, y cambiarlo obliga a tocar más sitios de los necesarios.

## Orden y dependencias

```mermaid
flowchart LR
    A["Bloque A<br/>terreno y sops"] --> B["Bloque B<br/>mecanismo"]
    B --> C["Bloque C<br/>rampa de arranque"]
    C --> D["Bloque D<br/>docs y cierre"]
    B --> E["Invariante 2<br/>en make ci"]
    E --> D
```

## Checkpoints

- **A:** `sops` y `age` instalados; el cifrado selectivo y el *round-trip* de §5 de
  la spec reproducidos a mano sobre una copia de `.env.example`, con las versiones
  anotadas en `operacion.md`.
- **B:** `make env` materializa `.env` desde `secrets/dev.env`, `make env-check` está
  en verde sin la llave, y el test del invariante 2 falla a propósito si se añade un
  campo `Secret` a `Settings` sin clasificarlo.
- **C:** en un directorio limpio, `git clone` + llave + `make up` levanta el stack sin
  pedir ningún valor. `make twg-credentials` deja el token en el fichero cifrado, no
  en `.env`.
- **D:** `make ci` en verde, `make docs-check` en verde y los documentos vivos
  describen el sistema resultante.

## Riesgos

Los de la spec §6. Además, los que aparecen al bajar al código:

| # | Riesgo | Mitigación |
|---|---|---|
| R1 | La verificación de §5 falla en algún punto (p. ej. `sops edit` no conserva un comentario raro) | El bloque A existe para que falle **antes** de escribir el mecanismo. Si falla, se enmienda la spec, no se parchea el script |
| R2 | `make twg-credentials` escribe en un `.env` que el siguiente `make env` pisa, y el worker arranca sin credencial de Bitbucket | SV13 lo mueve al fichero cifrado. Es la parte de la iniciativa con más superficie: el token es de una sesión, no un valor fijo |
| R3 | El primer `secrets/dev.env` se genera cifrando `.env.example` con `change-me` en los 21 secretos, y el repo queda con una plantilla cifrada que no arranca | El cifrado se hace **después** de rellenar los valores reales en local, y el criterio de hecho lo comprueba con un `make up` limpio. Cifrar placeholders sería versionar el fallo |
| R4 | El test del invariante 2 se escribe contra la lista de hoy y deja de proteger al cambiar `Settings` | Se deriva de `Settings.model_fields` en cada corrida, nunca de una lista copiada. SV9 incluye el caso «campo nuevo sin clasificar → rojo» |
| R5 | `make env` pisa un `.env` con cambios manuales que alguien cree suyos | Es el diseño (D3), pero el mensaje de `materialize` lo dice al terminar, y `operacion.md` §3 lo repite en la primera línea |
