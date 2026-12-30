Última modificación: 2026-12-31 | Creado: 2026-12-28

# Solo se hace oficial una grabación que se puede medir

> **Estado:** implementada

> **Implementada:** 2026-12-30 (PR #152). La medida en `measure_recording()` y `promote()`, y la ficha en `candidate_diff()`, de `src/agent_review/eval_jobs.py`; la huella `measure_digest()` en `src/agent_review/eval_runs.py`, que da la rama desde `src/agent_review/gold_git.py` y sirve `src/agent_review/stack_status/main.py`; las rutas en `src/agent_review/web/eval_api.py`; los avisos en `escritorio/src/panels/desk/CandidateCard.tsx`; el test de todas las oficiales en `tests/eval/test_eval_goldset.py`. La regla está en el [ADR-0086](../../../adr/0086-solo-se-hace-oficial-lo-medible.md).

## Objetivo

Que **Hacerla oficial** se niegue antes de escribir si la grabación no se puede
medir, y que avise si es más antigua que la oficial. Y que, si una rota entra por
otro camino, el CI lo diga.

### Lo que pasó

El 2026-12-28 se hizo oficial `gr-7ffd8afa` (`l-inventario`, `recorded_completa.json`)
desde el escritorio. El commit y el push salieron bien; la grabación no servía y hubo
que revertirla.

| | Oficial de antes (`gr-6043c48f`) | La que entró (`gr-7ffd8afa`) |
|---|---|---|
| Grabada (hora española) | 27 dic, 21:09 | 27 dic, 20:07 |
| Llamadas | 165 | 106 |
| Medida con el código de la rama | válida | «medida inválida»: el prompt de `correctness` no casa |

La rota se grabó cuando el lector del gold set aún servía ficheros `.pyc`. Nada la
paró, por tres motivos:

1. **La huella solo mira el caso.** `case_fingerprint` no cambia si cambian los
   prompts. La ficha no decía «caducada» y `promote()` la aceptó.
2. **Medirla antes no habría avisado.** «Medir con esta grabación» lo hace el
   `eval-worker`, que seguía con una imagen anterior al arreglo. Con ese código la rota
   sale válida y la buena, inválida: justo al revés que con el de la rama.
3. **El CI no reproduce todas las oficiales.** Con la rota en el repo, los 308 tests
   del gold set pasaron.

`make eval-barrido` y `make eval-examen` parten de esa grabación, así que el caso les
dejó de servir sin que nadie lo viera.

## No-objetivos

- Exigir buena nota. Una grabación que cae en trampas o pierde defectos se puede hacer
  oficial: es lo que el modelo contestó.
- Volver a hacer oficial una anterior desde el escritorio. Se recupera con `git revert`.
- Avisar de que el `eval-worker` va atrasado al grabar o medir (D10).
- Cambiar qué entra en `case_fingerprint`. Invalidaría todas las grabaciones.

## Decisiones

Aprobadas con la spec el 2026-12-28.

- **D1. `promote()` mide antes de escribir.** Reproduce la candidata en su caso, con la
  configuración que da su fichero (`config_of_recording()`). Si la medida es inválida, se
  niega con el motivo y no toca nada. Vale igual para el botón y para
  `make eval-promover`, que comparten la función. No llama al modelo.
- **D2. Inválida no es suspensa.** Solo cuenta que la reproducción no se pueda hacer. Una
  compuerta que salta (`trampa`, P0 perdido) no impide hacerla oficial.
- **D3. En el escritorio mide `web`, en la propia petición.** Tarda 0,6 s con la
  grabación más larga de `l-inventario`. No encola: el `eval-worker` puede estar parado,
  ocupado con una medida de pago o atrasado. Precisa el
  [ADR-0078](../../../adr/0078-el-gold-set-se-opera-desde-el-escritorio.md), que dice que
  `web` no mide: sigue sin medir para nadie, no guarda corrida y no gasta. Va en un ADR
  nuevo.
- **D4. Si `web` lleva otro código que la rama, se dice.** `web` mide con el código de su
  imagen y el commit va a la rama. `stack-status`, que ve el repo, da la huella de la rama
  en `GET /gold/code-digest` y `web` la compara con la suya. Es `measure_digest()`: los
  `.py`, las guías de `personas/` y `references/` de la skill. Si
  difieren, la negativa añade «`web` lleva otro código que la rama: haz `make up` y
  vuelve a intentarlo», y una medida válida sale con ese aviso en el diálogo. No se niega
  solo por eso: en desarrollo difieren casi siempre. *Enmienda (2026-12-30):* la huella
  era `code_digest()`, que no ve los prompts en markdown, y viajaba en
  `GET /gold/commit-ready`. Si la grabación no se puede medir, el aviso sale en la propia
  ficha, porque el botón que abre el diálogo está desactivado.
- **D5. La ficha lo enseña antes de pulsar.** `GET /api/eval/candidates/{id}` dice si se
  puede medir. Si no, sale la etiqueta «no se puede medir» con el motivo y el botón queda
  desactivado, como con «caducada». `promote()` lo vuelve a comprobar.
- **D6. Aviso si es más antigua.** Se busca qué candidata tiene el mismo contenido que el
  fichero oficial. Si se grabó después que esta, el diálogo lo dice con las dos fechas. Si
  la oficial no salió de una candidata, no se sabe su fecha y no se avisa. Avisa, no
  impide: volver a una anterior puede ser lo que se quiere.
- **D7. El CI reproduce todas las oficiales.** Un test por cada `recorded*.json` de
  `tests/eval/gold/`, que falla si la medida es inválida. Es la comprobación exacta,
  porque usa el código de la rama. Cubre lo que D4 no puede y los commits a mano. Se
  salta `recorded_referencia.json`, que está grabada con otra cola a propósito y no la
  lee ninguna configuración.
- **D8. «Oficial» es la que está en el caso.** Una candidata que se hizo oficial y ya no
  coincide con el fichero deja de decir «oficial desde…» y dice «fue oficial». Hoy
  `gr-7ffd8afa` sigue saliendo como oficial tras revertirla.
- **D9. El test de D7 bloquea el CI.** Un cambio de prompt que invalide las oficiales no
  se puede mergear sin regrabarlas. Si solo avisara, una rota podría llegar a `main`.
- **D10. El `eval-worker` atrasado va en otra iniciativa.** Es la causa de fondo:
  **Grabar de nuevo** con un código viejo paga por respuestas que no sirven. Afecta
  también a medir y grabar, y la comparación de D4 le sirve de base.

## Diseño o contrato

| Situación | `promote` por API | `make eval-promover` |
|---|---|---|
| Se puede medir | sigue como hoy | sigue como hoy |
| Se mide, pero salta una compuerta | sigue como hoy | sigue como hoy |
| Medida inválida | `409` con el motivo; no escribe | sale `2` con el motivo; no escribe |
| Inválida y `web` con otro código | `409`, con el aviso de `make up` | no aplica: monta el código de la rama |

`GET /api/eval/candidates/{id}` añade:

| Campo | Qué dice |
|---|---|
| `measurable` | `true` o `false`; `null` si el caso no está o ha caducado |
| `measure_error` | El motivo, si es `false` |
| `code_matches` | Si `web` lleva el código de la rama; `null` si no se sabe |
| `official` | La candidata que coincide con el fichero oficial (`id` y `created_at`), o `null` |

`promote()` escribe hoy en un directorio que puede no ser el del gold set (`--raiz`). La
medida usa ese mismo directorio.

## Riesgos

- **Negativa falsa por `web` atrasado.** Una grabación buena hecha con el código nuevo
  sale inválida en un `web` viejo. D4 dice cómo salir; `make eval-promover` también vale.
- **Aceptación falsa por lo mismo.** `web` viejo da por buena una rota. La para D7 en el
  PR, después del commit.
- **La ficha tarda más en abrirse**, alrededor de medio segundo. Si molesta, la medida se
  pide aparte.
- **El CI obliga a regrabar.** Un cambio de prompt que invalide las oficiales pone el CI
  en rojo hasta regrabarlas, y regrabar cuesta tokens. Es lo que se quiere (D9).

## Criterios de hecho

- Con el código de la rama, hacer oficial el contenido de `gr-7ffd8afa` se niega sin escribir ni
  commitear, desde el escritorio y desde la consola, y el motivo se lee en la pantalla.
- Una candidata que cae en trampas pero se puede medir se hace oficial.
- La ficha de una candidata anterior a la oficial avisa, con las dos fechas.
- Tras revertir una oficial, su ficha dice «fue oficial».
- Con `gr-7ffd8afa` puesta a mano en `l-inventario`, el CI falla y nombra el caso y el
  fichero. Con las oficiales de hoy, pasa.
- Ninguna comprobación llama al modelo ni guarda una corrida.
- La ayuda de «Grabación provisional» y de «Problemas» explica las etiquetas nuevas.

## Preguntas abiertas

Ninguna. Las dos del borrador se resolvieron el 2026-12-28 y son D9 y D10.
