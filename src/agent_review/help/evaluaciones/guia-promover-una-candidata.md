---
title: "Guía: promover una candidata"
order: 140
kind: guia
summary: Llevar una grabación candidata al repositorio para que la use la guardia.
---

[Promover](glosario#promover) es copiar una candidata dentro de su caso, en el repositorio, para que pase a ser la grabación [versionada](glosario#grabacion-versionada). Desde ese commit, la guardia la usa.

## Para qué sirve

Para dar por buena una grabación hecha desde el escritorio después de medirla.

## Antes de empezar

- Necesitas una consola en el repositorio, con permiso para hacer commits.
- El stack tiene que estar en marcha: la candidata está en su base de datos.
- Mide antes la candidata con «Usar en replay». Ver [regrabar un caso](guia-regrabar-un-caso).
- No gasta.

## Paso 1. Copia la orden

Abre la [pantalla de la candidata](pantalla-candidata). En «Promoverla» está la orden con su nombre. Pulsa el icono de copiar:

```
make eval-promover CANDIDATA=gr-1a2b3c4d
```

## Paso 2. Ejecútala en la consola

Desde la raíz del repositorio. Si todo va bien, escribe la grabación en `tests/eval/gold/<caso>/` y marca la candidata como promovida.

## Paso 3. Revisa el cambio

```
git diff tests/eval/gold/
```

Debe cambiar solo el fichero de grabación del caso.

## Paso 4. Haz el commit

Con un mensaje que diga qué caso se regrabó y por qué. Desde ese commit, `make eval` y la guardia usan esa grabación.

## Paso 5. Comprueba

En el escritorio, recarga la pantalla Gold set: la grabación del caso sale en verde y la candidata dice «promovida». Lanza un Replay para confirmar que el caso ya mide.

> [!NOTE]
> El servicio que mide desde el escritorio lee el gold set de tu copia del repositorio. Con el compose local, la grabación promovida se ve enseguida; en otros despliegues, cuando llegue el commit.

## Qué hacer si…

La orden sale con error, sin escribir nada, en estos casos:

| Mensaje | Qué hacer |
|---|---|
| `eval-promover pide CANDIDATA=gr-...` | Falta el nombre de la candidata |
| la base no responde | Arranca el stack |
| no existe la candidata | Revisa el nombre |
| ya se promovió | No hace falta hacer nada |
| el caso cambió desde que se grabó la candidata | La huella ya no casa: graba otra |

## Para profundizar

`make eval-promover` corre `scripts/eval.py promover` en un contenedor de un solo uso de `eval-worker`, en la red del stack y con tu usuario, porque Postgres no publica puerto. Monta `tests/eval/gold` con escritura y el código de tu árbol de trabajo en solo lectura. Llama a `eval_jobs.promote()`, que comprueba la huella del caso, escribe el `recorded*.json` y marca `promoted_at` en `eval_recordings`. Fuera de compose, con una base accesible por `DATABASE_URL`: `uv run --extra dev python scripts/eval.py promover --candidata <id>` (ADR-0078, «El gold set se opera desde el escritorio»).

## Ver también

- [Pantalla: candidata](pantalla-candidata)
- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: pasar la guardia](guia-pasar-la-guardia)
- [Glosario: promover](glosario#promover)
