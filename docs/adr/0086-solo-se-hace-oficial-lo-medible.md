# ADR-0086 — Solo se hace oficial una grabación que se puede medir

- **Estado:** Aceptado
- **Fecha:** 2026-12-28 (puntos 1, 5 y 6 corregidos el 2026-12-30)

Precisa el punto 2 y el punto 4 de
[ADR-0078](0078-el-gold-set-se-opera-desde-el-escritorio.md): `web` sigue sin
medir para nadie —no encola, no guarda corrida y no gasta—, pero al hacer
oficial una grabación la reproduce en la propia petición para saber si se puede
medir. Enmienda el punto 4 de
[ADR-0082](0082-hacer-oficial-desde-el-escritorio.md): la medida se niega antes
de escribir y el CI reproduce todas las oficiales.

## Contexto

El 2026-12-28 se hizo oficial `gr-7ffd8afa` (`l-inventario`,
`recorded_completa.json`) desde el escritorio. El commit y el push salieron
bien, pero la grabación no servía y hubo que revertirla.

Se grabó cuando el lector del gold set aún servía ficheros `.pyc`. Nada la paró:

1. `case_fingerprint` no cambia si cambian los prompts, así que la ficha no la
   daba por caducada y `promote()` la aceptó.
2. «Medir con esta grabación» lo hacía `eval-worker`, que llevaba una imagen
   anterior al arreglo: con ese código la rota salía válida y la buena,
   inválida, justo al revés que con el de la rama.
3. Los 308 tests del gold set no reproducían todas las oficiales.

## Decisión

1. **Una sola función dice si una grabación se puede medir.** Vive en
   `eval_jobs.measure_recording()`: recibe el contenido, el nombre del fichero y
   el directorio del caso, y devuelve el motivo o `None`. La usan `promote()`,
   la ficha y el test del CI. Reproduce el caso con la configuración que da el
   fichero (`config_of_recording()`), con la salida descartada, sin guardar
   corrida y sin llamar al modelo. En *replay* no espera entre reintentos. Si una
   grabación de `correctness` trae llamadas del verificador, también se reproducen.
2. **Inválida es lo que no se puede reproducir.** Solo cuenta que la medida no
   se pueda hacer: la grabación ilegible, una huella que no casa o un lote sin
   revisar. Una compuerta que salta (trampa, P0 perdido) no impide hacerla
   oficial: la medida se hizo.
3. **`promote()` mide antes de escribir.** Si la medida es inválida, se niega
   con el motivo y no toca el fichero. Vale igual para el botón y para
   `make eval-promover`, que comparten la función: por la API es `409`, por la
   consola sale `2`.
4. **En el escritorio mide `web`, en la propia petición.** Tarda menos de un
   segundo con la grabación más larga. No encola: el `eval-worker` puede estar
   parado, ocupado o atrasado. `web` sigue sin medir para nadie: no guarda
   corrida y no gasta.
5. **Si `web` lleva otro código que la rama, se dice.** `stack-status` devuelve
   en `GET /gold/code-digest` la huella `measure_digest()` de la rama: los `.py`
   de `src/agent_review`, las guías de `personas/` y `references/` de la skill,
   que entran en los prompts. `web` compara con la suya: si difieren, la negativa
   añade que hace falta `make up` y la ficha sale con ese aviso en el diálogo. No
   se niega solo por eso, porque en desarrollo difieren casi siempre. La ruta no
   hace las comprobaciones del commit: abrir una ficha no llama a git ni firma.
6. **La ficha lo enseña antes de pulsar.** `GET /api/eval/candidates/{id}`
   añade `measurable`, `measure_error`, `code_matches` y `official`. Si no se
   puede medir, sale la etiqueta «no se puede medir» con el motivo y el botón
   queda desactivado, como con «caducada». `promote()` lo vuelve a comprobar. Si
   además `web` lleva otro código, la ficha pide `make up` antes de grabar otra.
7. **Aviso si es más antigua.** Se busca qué candidata tiene el mismo contenido
   que el fichero oficial. Si la oficial se grabó después, el diálogo lo dice
   con las dos fechas. Si la oficial no salió de una candidata, no se sabe su
   fecha y no se avisa. Avisa, no impide.
8. **«Oficial» es la que está en el caso.** Una candidata que se hizo oficial y
   ya no coincide con el fichero deja de decir «oficial desde…» y dice «fue
   oficial». Hoy `gr-7ffd8afa` sigue saliendo como oficial tras revertirla.
9. **El CI reproduce todas las oficiales.** Un test por cada `recorded*.json`
   de `tests/eval/gold/` (salvo `recorded_referencia.json`, que está grabada con
   otra cola a propósito y no la lee ninguna configuración) falla si la medida
   es inválida. Es la comprobación exacta, porque usa el código de la rama, y
   bloquea el CI: un cambio de prompt que invalide las oficiales no se puede
   mergear sin regrabarlas.

## Consecuencias

- Una grabación que no se reproduce con el código de la rama no se puede hacer
  oficial: ni por el botón ni por `make eval-promover`.
- Si `web` va atrasado, una grabación buena hecha con el código nuevo sale
  inválida y la negativa dice que hay que hacer `make up`. Una rota puede
  pasar la medida de un `web` viejo; la para el test del CI en el PR.
- La ficha tarda alrededor de medio segundo más en abrirse, porque mide al
  pedirla. No guarda el resultado en caché: depende del código y del caso.
- Un cambio de prompt que invalide las oficiales pone el CI en rojo hasta
  regrabarlas. Regrabar cuesta tokens.
- `stack-status` tiene una ruta más, `GET /gold/code-digest`. Si no la tiene o no
  contesta en 5 s, equivale a «no se sabe» y no se añade el aviso.

## Alternativas descartadas

- **Medir con `eval-worker` antes de promover.** Depende de que el worker esté
  parado, libre y al día; precisamente el atraso del worker fue lo que dejó
  pasar la rota.
- **Exigir buena nota para hacer oficial.** Una grabación que cae en trampas o
  pierde defectos es lo que el modelo contestó; la nota la decide quien opera.
- **Cambiar `case_fingerprint` para incluir los prompts.** Invalidaría todas
  las grabaciones existentes.
- **Avisar solo en el CI, sin negar antes de escribir.** La rota entraría en
  `main` si nadie mira el PR; negar antes evita el commit.
