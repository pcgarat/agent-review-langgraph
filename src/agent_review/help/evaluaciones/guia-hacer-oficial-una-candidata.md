---
title: "Guía: hacer oficial una candidata"
order: 140
kind: guia
summary: Llevar una grabación candidata al repositorio para que la use la prueba de regresión.
---

[Hacer oficial](glosario#hacer-oficial) una candidata es copiarla dentro de su caso, en el repositorio, para que pase a ser la grabación [oficial](glosario#grabacion-oficial). Desde ese commit, la prueba de regresión la usa.

## Para qué sirve

Para dar por buena una grabación hecha desde el escritorio después de medirla.

## Antes de empezar

- Necesitas una consola en el repositorio, con permiso para hacer commits.
- El stack tiene que estar en marcha: la candidata está en su base de datos.
- Mide antes la candidata con «Usar en una repetición». Ver [regrabar un caso](guia-regrabar-un-caso).
- No gasta.

## Paso 1. Copia la orden

Abre la [pantalla de la candidata](pantalla-candidata). En «Hacerla oficial» está la orden con su nombre. Pulsa el icono de copiar:

```
make eval-promover CANDIDATA=gr-1a2b3c4d
```

## Paso 2. Ejecútala en la consola

Desde la raíz del repositorio. Si todo va bien, escribe la grabación en `tests/eval/gold/<caso>/` y marca la candidata como oficial.

## Paso 3. Revisa el cambio

```
git diff tests/eval/gold/
```

Debe cambiar solo el fichero de grabación del caso.

## Paso 4. Haz el commit

Con un mensaje que diga qué caso se regrabó y por qué. Desde ese commit, `make eval` y la prueba de regresión usan esa grabación.

## Paso 5. Comprueba

En el escritorio, recarga la pantalla Casos de referencia: la grabación del caso sale en verde y la candidata dice «ya es oficial». Lanza una Repetición para confirmar que el caso ya mide.

> [!NOTE]
> El servicio que mide desde el escritorio lee los casos de referencia de tu copia del repositorio. Con el compose local, la grabación oficial nueva se ve enseguida; en otros despliegues, cuando llegue el commit.

## Qué hacer si…

La orden sale con error, sin escribir nada, en estos casos:

| Mensaje | Qué hacer |
|---|---|
| `eval-promover pide CANDIDATA=gr-...` | Falta el nombre de la candidata |
| la base no responde | Arranca el stack |
| no existe la candidata | Revisa el nombre |
| ya se promovió | Ya es oficial: no hace falta hacer nada |
| el caso cambió desde que se grabó la candidata | La huella ya no coincide: graba otra |

## Para profundizar

`make eval-promover` corre `scripts/eval.py promover` en un contenedor de un solo uso de `eval-worker`, en la red del stack y con tu usuario, porque Postgres no publica puerto. Monta `tests/eval/gold` con escritura y el código de tu árbol de trabajo en solo lectura. Llama a `eval_jobs.promote()`, que comprueba la huella del caso, escribe el `recorded*.json` y marca `promoted_at` en `eval_recordings`. Fuera de compose, con una base accesible por `DATABASE_URL`: `uv run --extra dev python scripts/eval.py promover --candidata <id>` (ADR-0078, «El gold set se opera desde el escritorio»).

## Ver también

- [Pantalla: candidata](pantalla-candidata)
- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: pasar la prueba de regresión](guia-pasar-la-prueba-de-regresion)
- [Glosario: hacer oficial](glosario#hacer-oficial)
