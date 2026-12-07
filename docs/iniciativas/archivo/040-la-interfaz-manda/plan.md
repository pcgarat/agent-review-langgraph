Última modificación: 2026-12-05 | Creado: 2026-12-05

# Plan: lo que se publica en la interfaz manda sobre todo

## Overview

Se avanza de lo más pequeño a lo más grande y cada bloque deja el sistema
desplegable. Primero se quitan las dos precedencias sin datos nuevos (el candado y
la foto fija). Después el techo de autonomía pasa a ser un dial, luego los diales
simples de «Operación» y, al final, los tres diales documento, que son los que más
tocan el escritorio. Cada migración siembra lo que hoy es efectivo, así que ningún
despliegue intermedio cambia una review.

## Decisiones de implementación

- **Candado (D1):** `panel_config_lock` pasa a la lista de variables retiradas que
  `Settings` ignora con aviso (el mismo filtro que 039 D1). Desaparecen `lock_names`,
  la rama `locked` de `document_for`, el campo `locked` de `/api/config` y el estado
  bloqueado de `SettingRow` en el escritorio y en `frontend/`. El panel antiguo solo
  deja de pintar el candado: no se rediseña.
- **Foto (D3, D4):** `choose_document` devuelve lo publicado siempre. Si el
  checkpoint trae `engine` y `models`, esos dos se copian de la foto del hilo sobre lo
  publicado (`engines.py` ya sabe leerlos). `repin_dials` se retira de
  `domain.models` y del panel. La foto pasa a ser una lista de tramos
  `{revision, at}` en el estado, para que la ficha la enseñe.
- **Autonomía (D2):** dial `max_autonomy` con `Literal["report","fix_with_approval","fix_auto"]`.
  La migración `0003` calcula `min(yaml.max_autonomy, override)` leyendo el YAML del
  repo en el momento de escribirla y deja el resultado **escrito** en la migración,
  como hizo `0002`. `load_policy` deja de leer `max_autonomy` y lo recibe por
  argumento. `reject_if_cap_raised` y `_lower_cap` se borran.
- **Operación (D9):** los nuevos campos llevan `Dial` y sección «Operación».
  `process_requirements` deja de mirar `teams_enabled`, `sandbox_enabled` y
  `llm_reviewer_enabled`: exige los secretos de una integración solo si están
  presentes a medias (fail-closed se mantiene para lo parcial). Una validación nueva
  en `document_for` rechaza encender una integración sin sus secretos.
- **Documentos (D7, D8):** un marcador `DocumentDial(loader=…)` junto a `Dial`. El
  valor es un `dict`; `_coerce` acepta texto YAML o un objeto y lo pasa por el
  cargador, que hoy recibe una ruta y pasa a aceptar también un `Mapping`. El
  escritorio añade `YamlField` (editor de texto con monoespaciada y el error de
  línea debajo).
- **Retirada de ficheros (D10):** en el mismo bloque que su migración, porque la
  migración lleva el contenido escrito. Los tests que leen `config/*.yaml` pasan a
  usar fixtures en `tests/fixtures/`.

## Orden y dependencias

```mermaid
flowchart TD
  B1[B1 candado y foto] --> B2[B2 autonomía como dial]
  B2 --> B3[B3 diales de Operación]
  B2 --> B4[B4 diales documento]
  B3 --> B5[B5 escritorio]
  B4 --> B5
  B5 --> B6[B6 documentación y cierre]
```

B3 y B4 son independientes entre sí. B4 necesita B2 porque `autonomy_policy` es lo
que queda del YAML tras sacar `max_autonomy`.

## Checkpoints

- **B1:** `make test` en verde. Un test reanuda un hilo tras publicar otro
  `llm_max_findings` y ve el valor nuevo con el motor y los modelos viejos.
- **B2:** `make test` en verde. Tras `0003`, el `max_autonomy` efectivo en
  desarrollo es `report`.
- **B3:** `make test` y `make env-check` en verde. `grep` de las variables de
  «Operación» en `secrets/dev.env` y `docker-compose.yml`: cero resultados.
- **B4:** `make test` en verde con `config/autonomy.yaml`, `config/models.yaml` y
  el perfil borrados.
- **B5:** `make escritorio-check` en verde.
- **B6:** `make ci` y `make docs-check` en verde. Prueba humana con `make up`.

## Riesgos

- **El grafo `llm` lee `models.yaml` en muchos sitios.** Antes de B4, buscar todos los
  `load_models_config` y que pasen por un único proveedor que lea el dial.
- **Hilos anteriores sin `engine`/`models` en la foto.** Montan con lo publicado
  entero. Hoy no hay ninguno en vuelo de antes de 036; se acepta, como en 039.
- **Tamaño del documento.** `models.yaml` y el perfil hacen crecer `panel_config` de
  unos cientos de bytes a decenas de KB por revisión. Es poco para Postgres; no se
  hace nada.
