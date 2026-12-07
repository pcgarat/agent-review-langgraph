# ADR-0042 — El motor y el modelo se eligen desde el panel y se fijan por review

- **Estado:** Aceptado (el valor inicial desde el entorno del punto 1 y el motor del entorno para un hilo anterior del punto 2, sustituidos por [ADR-0044](0044-los-diales-viven-en-la-base-de-datos.md); `repin_dials` del punto 2, retirado por [ADR-0045](0045-lo-publicado-manda-en-cada-tramo.md). El dial vacío como herencia del YAML en el punto 3 y los `bindings` del anuncio en el punto 4, sustituidos el 2026-12-07 por [ADR-0061](0061-un-solo-sitio-por-modelo.md))
- **Fecha:** 2026-12-04

Spec: [036](../iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md). Sustituye
[ADR-0028](0028-cli-claude-fuera-del-worker.md) §4 («`REVIEW_ENGINE` leído al
arrancar; no hay interruptor») y la consecuencia de
[ADR-0037](0037-la-skill-con-un-backend-ajeno.md) según la cual el destino del
CLI se elige en la página `/claude` y `llm` no se elige ahí. Amplía la foto de
diales de [ADR-0031](0031-configuracion-desde-el-panel.md).

## Contexto

El motor (`llm` o `claude`) se leía del entorno del worker al arrancar, y el
destino del CLI (Anthropic o un modelo del clúster) se elegía en `/claude`, que
lo guardaba en `backend.json`. Elegir deepseek en esa página seguía corriendo la
skill de Claude Code, no el grafo de personas: el operador no tenía forma de
cambiar de motor sin tocar el entorno y reiniciar el worker. Con el motor `llm`,
el modelo de cada rol solo se cambiaba editando `config/models.yaml`.

## Decisión

1. **Motor y modelos son diales.** `review_engine`, `claude_model` y un
   `llm_model_<rol>` por cada rol de `config/models.yaml` viven en la sección
   «Motor» de `/config` y se publican como el resto (ADR-0031). El entorno solo
   da el valor inicial.
2. **Cada review fija los suyos al empezar.** La foto de diales del hilo
   (`dial_snapshot`) guarda `engine` y `models` (rol → modelo resuelto; `cli`
   con `claude`). Reanudar o reintentar los conserva aunque lo publicado
   cambie, también con `repin_dials`. Un hilo anterior corre con el motor del
   entorno y el YAML.
3. **Un dial de modelo vacío es el YAML, `off` apaga el rol.** El registro de
   cada review se revalida con las reglas del YAML: el verificador no comparte
   modelo con una persona encendida (009 V2) y queda al menos una persona. Un
   `ModelsConfigError` al montar va a la DLQ sin reintento.
4. **El worker anuncia lo que puede montar.** `reviews:worker:engines` (TTL
   180 s, refresco cada 60 s) lista los modelos de `llm` con sus `bindings` y,
   si el runner responde, cada modelo del CLI con su disponibilidad. El panel
   rechaza con `400` un dial que cambia hacia algo que no está anunciado.
5. **El modelo del CLI viaja en cada `POST /run`.** `claude-runner` monta la
   jaula, el entorno del hijo y la comprobación de sesión de ese modelo. Se
   retiran `backend.json`, `GET`/`POST /api/claude/backend` y el selector de
   `/claude`.
6. **Un lanzamiento del panel lleva su motor.** `pipeline_id` `panel` con
   `llm` y `panel-claude` con `claude`, y `engine` en la petición: el mismo
   commit se puede revisar con los dos. Los modelos no viajan: se leen al
   montar, para que un job aparcado por sesión corra con el clúster si el
   operador cambia a él.

## Consecuencias

- Cambiar de motor o de modelo no reinicia nada: lo nota la siguiente review.
- El worker monta siempre el runner y el almacén de artefactos;
  `CLAUDE_RUNNER_URL` y `CLAUDE_RUNNER_TOKEN` son obligatorios en el worker
  aunque lo publicado sea `llm`.
- La ficha, el cuadro de mando y el historial enseñan el motor y los modelos de
  cada review, no los publicados ahora.
- Al publicar otro modelo del CLI, o pasar a `llm`, lo aparcado por el destino
  anterior vuelve a la cola (antes lo hacía el selector de `/claude`).
- Con el worker caído no hay anuncio: el panel no deja publicar el motor
  `claude` ni un modelo nuevo, y el resto de diales se guarda igual.
- *(Matiz, 2026-12-04.)* Olvidar no monta con los modelos fijados ni pasa por
  el runner: es la salida de un hilo cuyo modelo ya no está en el YAML o cuyo
  motor no está disponible. El artefacto del CLI es de un modelo
  (`<sha>@<modelo>.json`): otro modelo en el mismo commit vuelve a llamar al
  CLI en lugar de reutilizar hallazgos ajenos.

## Alternativas descartadas

- **Un motor por proceso, dos workers.** Duplica el consumo de la cola y la
  configuración, y no permite modelos distintos por rol.
- **Modelos en el `pipeline_id`.** Revisar con otros modelos sería otra
  ejecución sin pasar por «Olvidar»; multiplica las claves para un caso que el
  operador resuelve olvidando y relanzando.
- **Fijar los modelos al encolar.** Ataría a Anthropic un job aparcado por
  falta de sesión aunque el operador cambiara al clúster.
- **Leer el motor publicado en cada nodo.** Una review podría cambiar de motor
  a mitad; rompe la reanudación y el contrato de la foto.
