Última modificación: 2026-12-08 | Creado: 2026-12-08

# Gold set sintético

> **Estado:** implementada
>
> **Implementada:** 2026-12-08. El corpus vive en `tests/eval/gold/`
> (`s-reembolso`, `s-reintento`, `m-pedido`, `m-sesion`, `l-inventario`).
> Las bandas y el diff regenerable están en `tests/eval/goldset.py`.
> `make eval` sin grabación imprime el oráculo.
> [ADR-0066](../../../adr/0066-gold-set-sintetico.md).

## Objetivo

Tener un corpus con el que se pueda decir, más adelante, si el revisor
encuentra un fallo según lo escondido que esté y si denuncia código que está
bien. Varios tamaños de PR. Sin arrastrar la medida del PR #3.

## No-objetivos

- Grabar un modelo ni congelar un `expected_report.json`.
- Cambiar el matcher ([ADR-0025](../../../adr/0025-matcher-del-gold-set-mide-el-defecto.md)).
- Partir el recall por dificultad en el informe. La etiqueta guarda la
  dificultad; el número global no se parte todavía.
- Reescribir las specs archivadas que cuentan cómo se midió el PR #3. Solo se
  quita el enlace que apuntaba al fichero borrado.

## Decisiones

| ID | Decisión | Por qué |
|---|---|---|
| D1 | El corpus es código nuevo, en `tests/eval/gold/`, no un diff de este repo. | El caso viejo era este sistema revisándose a sí mismo, con una grabación caducada. |
| D2 | Cinco casos: dos S, dos M y uno L. Las bandas están en [ADR-0066](../../../adr/0066-gold-set-sintetico.md) y las exige el test. | Un solo salto de tamaño no dice nada. Tres bandas que no se solapan sí. |
| D3 | Cada defecto y cada trampa tiene `difficulty`: `obvio`, `local`, `cruce` o `sutil`. | La dificultad es el paso que hace falta, no la severidad. |
| D4 | `must_not_report` es comportamiento correcto que el diff hace parecer mal. El test ejecuta ese comportamiento. | Una trampa que en realidad es un bug infla la precisión al revés. |
| D5 | No hay grabación versionada. `make eval` imprime el oráculo. | Empezar de cero es no publicar un recall de mentira. |
| D6 | El `diff.patch` lo genera `tests/eval/goldset.py` con `difflib`, y el test comprueba que vuelve a salir igual. | Si el árbol y el diff se separan, la etiqueta apunta a una línea que el revisor no ve. |
| D7 | La pista de un `local` o un `cruce` queda en `evidence` / `evidence_file`. El test mira la distancia y que el otro fichero entre en el diff. | Si no, la dificultad es un adjetivo. |

## Diseño o contrato

Directorios: `s-reembolso`, `s-reintento`, `m-pedido`, `m-sesion`,
`l-inventario`.

| Caso | Tamaño | Qué se espera | Trampas |
|---|---|---|---|
| `s-reembolso` | S | El día del corte queda fuera (`obvio`) | La ruta pasa por `slug` (`local`). El importe en euros es `acceptable` |
| `s-reintento` | S | Agotar los intentos se devuelve como ok (`sutil`) | El socket lo cierra el llamador (`obvio`) |
| `m-pedido` | M | IVA sin escala (`obvio`), reserva que ignora `libre` (`local`), descuento restado dos veces (`cruce`) | La etiqueta está en céntimos (`obvio`). La versión la comprueba `Repo.guardar` (`cruce`) |
| `m-sesion` | M | Token en la bitácora (`obvio`), `time.time` contra `monotonic` (`sutil`), `salir` no llama a `revocar` (`cruce`) | `==` después de `compare_digest` (`obvio`). El CSRF lo rota el middleware (`cruce`) |
| `l-inventario` | L | Alta negativa (`obvio`), `pop()` en una cola FIFO (`local`), default no rastreado que pierde unidades (`cruce`), página 1 tratada como 0 (`sutil`) | Copia sin cerrojo (`obvio`), `texto` no es el asiento (`local`), la etiqueta no es la clave (`cruce`), intervalo semiabierto (`sutil`), delta 0 deja asiento (`local`), el día de caducidad entra (`obvio`), el cupo incluye el tope (`sutil`) |

El ancla es una línea añadida del diff. Dos etiquetas del mismo fichero están
a más de 5 líneas, la tolerancia del matcher.

## Riesgos

| Riesgo | Qué se hizo |
|---|---|
| Una trampa es un bug de verdad | El test ejecuta el `head`: la ruta rechaza `../`, el cupo no admite una de más, la copia no aliasa el dict |
| El README del caso grande delata los fallos | `docs/inventario.md` solo lista módulos. El contrato está en el fichero que corresponde |
| Sin herramientas, `local` y `cruce` salen como falso negativo | Está escrito en `docs/desarrollo.md`. La corrida que los mide lleva `TOOLS=1` |
| Un modelo inventa un fallo que no está etiquetado | Sigue siendo `fp_unknown`. No se rellena hasta ver una corrida real |

## Criterios de hecho

- `tests/eval/pr_3/` no está. `tests/eval/gold/` tiene los cinco casos, sin
  `recorded.json` ni `expected_report.json`.
- `test_eval_goldset` pasa: bandas, dificultades, ancla igual a la línea del
  `head`, línea añadida en el diff, pista de `local`/`cruce`, y el
  comportamiento de arriba.
- `make eval` (el `report` de `scripts/eval.py`) sale 0 e imprime
  `sin grabación: no hay medida`.
- [ADR-0066](../../../adr/0066-gold-set-sintetico.md), `CONTEXT.md` y
  `docs/desarrollo.md` describen este corpus.

## Preguntas abiertas

Ninguna. Partir el recall por dificultad espera a que exista una grabación.
