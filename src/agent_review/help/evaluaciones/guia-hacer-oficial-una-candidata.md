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

- Hace falta el rol de [operador](glosario#operador).
- El stack tiene que estar en marcha: la candidata está en su base de datos.
- Mide antes la candidata con «Usar en una repetición». Ver [regrabar un caso](guia-regrabar-un-caso).
- No gasta.

## Paso 1. Abre la candidata

Abre la [pantalla de la candidata](pantalla-candidata). Mira la diferencia con la oficial y las etiquetas del estado. El botón **Hacerla oficial** está desactivado si el caso cambió desde que se grabó.

## Paso 2. Confirma

Pulsa **Hacerla oficial**. El diálogo dice el caso, el fichero y que el commit irá a la rama actual. Solo entra ese `recorded*.json`. Pulsa **Hacer oficial**.

## Paso 3. Comprueba

La pantalla dice el commit, o que no hay commit nuevo si la grabación ya estaba igual en la rama. Recarga Casos de referencia: la grabación del caso sale en verde y la candidata dice «ya es oficial». Lanza una Repetición para confirmar que el caso ya mide.

Si quieres publicar la rama, usa **Subir la rama** en Casos de referencia. Enseña todos los commits por delante del remoto y pide confirmación.

> [!NOTE]
> El servicio que mide desde el escritorio lee los casos de referencia de tu copia del repositorio. Con el compose local, la grabación oficial nueva se ve enseguida; en otros despliegues, cuando llegue el commit.

## Desde la consola

`make eval-promover CANDIDATA=gr-…` escribe el fichero y no hace commit. Después revisa `git diff tests/eval/gold/` y haz el commit a mano.

## Qué hacer si…

| Mensaje | Qué hacer |
|---|---|
| Hacer oficial cambia la base: vuelve a pedirla con confirm | La API no escribe sin confirmación |
| el gold set no se puede escribir desde aquí | El despliegue no monta el repo con escritura |
| git no tiene user.name y user.email | Falta la identidad de git del host |
| ya se promovió | Ya es oficial: no hace falta hacer nada |
| el caso cambió desde que se grabó la candidata | La huella ya no coincide: graba otra |
| el fichero ya está en el caso, pero el commit no se hizo | Termina el commit a mano |

## Para profundizar

`POST /api/eval/candidates/{id}/promote` exige `confirm: true`. `web` llama a `eval_jobs.promote()`, que comprueba la huella, escribe el `recorded*.json` y marca `promoted_at`. Después pide a `stack-status` el commit de esa sola ruta (`gold_git.commit_recording`). `make eval-promover` sigue corriendo `scripts/eval.py promover` en un contenedor de un solo uso y no commitea (ADR-0082, «Hacer oficial una candidata desde el escritorio»).

## Ver también

- [Pantalla: candidata](pantalla-candidata)
- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: pasar la prueba de regresión](guia-pasar-la-prueba-de-regresion)
- [Glosario: hacer oficial](glosario#hacer-oficial)
- [Glosario: subir la rama](glosario#subir-rama)
