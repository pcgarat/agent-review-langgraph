Última modificación: 2026-12-31 | Creado: 2026-12-31

# 099 — La profundidad con suelo y el verificador medido

> **Estado:** implementada
>
> Se implementa con el encargo abierto del 2026-12-31 («mejorar el verificador y el resultado en
> general», sin nadie delante para contestar), no con una revisión punto por punto de esta spec.
> Lo que se decidió sin preguntar está en [plan.md](plan.md). El merge lo decide una persona.

## Objetivo

Que dos reviews del mismo cambio no salgan distintas porque una corrió con tres revisores y la
otra con diez, y saber por qué el verificador descarta defectos que existen antes de tocarlo.

Sale del criterio que la [098](../archivo/098-anclar-unir-y-despues-descartar/spec.md) dejó
sin cumplir: sus dos reviews de prueba del PR 137 perdieron defectos que la del 27 publicó.

### La profundidad

El nodo `depth` pregunta a un modelo si la review es `lite`, `focused` o `full`. Con `focused`
corren tres personas como mucho. El mismo diff no siempre recibe la misma respuesta:

| Diff | Líneas de código, sin tests | Una pasada | Otra pasada |
|---|---|---|---|
| PR 137, `c799729` | 650 | `full` (27 y segunda de la 098) | parcial, 3 revisores (primera de la 098) |
| `l-nomina` | 743 | `full` | `focused`, 3 revisores |

En `l-nomina` se perdió `cuota-por-diez-mil`. Una pasada razonó «lógica de nómina, dinero, con
fallos silenciosos» y la otra, «funciones puras que fallan ruidosamente».

**La causa está en el código.** La guía de `depth` es la de la skill `ce-code-review`, que da por
hechos unos suelos: si `hard_block_full` es cierto, la review es completa y el modelo no opina.
Ese dato lo calcula `review-scope.py`, un script de la skill. El motor `claude` lo tiene; el
grafo `llm` no lo ejecuta ni lo sustituye. El modelo lee una regla sobre un dato que nadie le da.

La [077](../archivo/077-puerta-y-orquestador/spec.md) (decisión 5) ya previó calcular la banda
de tamaño en código, en una iniciativa propia, cuando hubiera datos.

### El verificador

De los defectos que la del 27 publicó y están en la referencia, las reviews de la 098
refutaron estos:

| Hallazgo refutado | El defecto de fondo | Lo que dice el título |
|---|---|---|
| «El push sin upstream sube la rama entera y no avisa» | Existe: el resumen no enseña los ficheros que se suben | Falso en parte: el diálogo avisa de que creará el upstream |
| «El commit se hace aunque el fichero no cambie» | Existe: la pantalla anuncia un commit que no se hizo | Falso: el commit no se hace |
| «El commit no se hace si el fichero ya estaba versionado» | El mismo | Falso: se hace si el contenido cambió |

La hipótesis es que **refuta la frase y con ella cae el defecto**. No está probada: la medida no
guardó los motivos. También puede pasar que el revisor lo cuente mal y refutar sea lo correcto.

Falla además en el otro sentido. En la segunda review se publicaron cuatro hallazgos que no se
sostienen al leer el código: dos confirmados y dos sin confirmar, publicados un escalón por
debajo. Y oscila: sobre los mismos 25 candidatos dejó 14 sin decidir en una pasada y 3 en otra.

## No-objetivos

- Quitar `lite` y `focused`. En un cambio pequeño ahorran, y ahí decide el modelo como hoy.
- Cambiar qué personas corren en cada profundidad, o lo que admite la puerta.
- Cambiar el modelo del verificador o de los revisores.
- Reescribir el *prompt* del verificador sin una medida que diga qué cambiar.
- Mejorar lo que ningún revisor encuentra. «Se sube algo distinto de lo confirmado» no apareció
  en ninguna de las dos reviews, y el verificador no puede hacer nada con eso.

## Decisiones

Propuestas, pendientes de aprobación.

### A. Un suelo en código para la profundidad

- **D1. El suelo se calcula, no se pregunta.** Si se cumple, la review es `full` y `depth` no
  llama al modelo. En el PR 137 eso ahorra unos 17 600 tokens por review.
- **D2. Tres motivos, los de la skill:** 200 líneas cambiadas o más de código sin contar tests,
  una migración, o un fichero cuyos cambios no se pueden contar.
- **D3. Se reutiliza lo que hay.** `scope` ya clasifica los ficheros y cuenta sus líneas
  (`churn`), y `gate.py` ya usa 200 para `maintainability`. El suelo cuenta lo mismo.
- **D4. El modelo solo puede subir.** Un cambio de CI no puede ser `lite`, también como en la
  skill. Por debajo del suelo decide el modelo, y recibe las líneas contadas.
- **D5. El motivo se ve.** `review_depth_reason` dice «suelo: 743 líneas de código» y el
  recorrido lo enseña igual que hoy.

Qué cambiaría en los casos conocidos:

| Caso | Líneas | Suelo |
|---|---|---|
| `l-nomina` | 743 | `full` |
| PR 137, `c799729` | 768 | `full` |
| PR 137, `335da61` | 1125 | `full` |
| `l-inventario` | 251 | `full` |
| `m-pedido`, `l-despensa`, `m-sesion` | 76, 62 y 60 | decide el modelo |
| `s-reembolso`, `s-reintento` | 6 y 5 | decide el modelo |

Son las líneas de `churn`. El script de la skill da 650 y 904 en el PR 137, porque no cuenta
los tests del escritorio; el resultado es el mismo.

### B. Medir el verificador antes de tocarlo

- **D6. `medir_review.py` guarda lo que hoy se pierde:** la profundidad y su motivo, y por
  hallazgo el veredicto, el motivo y las citas.
- **D7. Un banco fijo con el PR 137.** Los hallazgos ya guardados, marcados a mano como cierto,
  falso o «cierto pero mal contado». Se repite solo el verificador, tres pasadas, con
  `medir_verify.py`. Lo marca una persona o lo revisa.
- **D8. Tres cifras:** ciertos refutados, falsos publicados y hallazgos que cambian de destino
  entre pasadas.
- **D9. Según lo que salga, un solo cambio**, que se aprueba aparte con esas cifras:

  | Si lo que domina es… | Se propone… |
  |---|---|
  | Refuta el título y pierde el defecto | Que pueda confirmar el defecto corregido: el título y el escenario pasan a ser los suyos |
  | El revisor cuenta algo falso | Dejar el verificador y trabajar la guía de los revisores |
  | Cambia de una pasada a otra | Una segunda opinión solo cuando refuta un `P0` o un `P1` |
  | Publica lo que no pudo confirmar | Revisar qué se publica un escalón por debajo |

**Enmienda del 2026-12-31.** El encargo abierto cambia «un solo cambio» por los que la medida sostenga.
Se hicieron dos de la tabla, el título corregido y lo que se publicaba sin mirar, y uno que no
estaba: que un fallo diga quién da la entrada
([ADR-0097](../../adr/0097-un-fallo-dice-quien-da-la-entrada.md)). La segunda opinión no se hizo:
ningún defecto etiquetado se refutó, y cuesta el doble. Los hallazgos del PR 137 los marcó Claude
leyendo el código; conviene que una persona mire los dudosos.

## Diseño o contrato

- `gate.py` gana una función pura, `depth_floor(diff, coverage) -> str | None`, que devuelve el
  motivo o nada. La llama el nodo `depth` antes de preguntar. Los tests y la documentación no
  cuentan en ninguno de los tres motivos (enmienda del 2026-12-31: una captura en `docs/` no
  obliga a una review completa).
- El estado no cambia: `review_depth` y `review_depth_reason` ya existen. Un hilo a medias se
  lee igual.
- Con el orquestador apagado (sin modelo) no cambia nada: ya corre como completa.
- El harness usa el mismo grafo, así que el suelo vale también en el gold set.
- La salida de `medir_review.py` gana `profundidad` y `veredictos`. No la lee ningún otro
  programa.
- Un ADR nuevo recoge el suelo. Matiza el
  [ADR-0068](../../adr/0068-orquestador-en-el-grafo-llm.md).

## Riesgos

- **Hay que regrabar.** Sin la llamada a `depth`, cambian las grabaciones de `l-nomina` y
  `l-inventario`. Si además se le pasan las líneas al modelo (D4), cambian las de los siete
  casos. Las seis de la 098 costaron unos 25 minutos.
- **Gasta más en cambios grandes que hoy salen parciales.** Una review parcial del PR 137 gastó
  1,5 M de tokens y una completa, 3,2 M. Es el precio de mirarlo entero.
- **El suelo mira el tamaño, no el riesgo.** Un cambio pequeño en dinero o en permisos sigue
  dependiendo del modelo.
- **Un solo PR no representa a todos.** El banco del PR 137 dice qué falla ahí. Antes de cambiar
  el verificador hay que comprobarlo también en el gold set.

## Criterios de hecho

- [x] `l-nomina`, `l-inventario` y el PR 137 salen `full` sin llamar al modelo.
- [x] Los casos por debajo del suelo siguen preguntando al modelo.
- [x] `l-nomina` vuelve a encontrar al menos 6 de sus 7 defectos. Se publican 6; el examen reconoce 5
  ([plan.md](plan.md)).
- [x] La medida del verificador da las tres cifras de D8, con el motivo de cada veredicto.
- [x] Hay una decisión escrita sobre D9, aunque sea no cambiar nada.
- [x] `make ci` en verde.

## Preguntas abiertas

Contestadas con la recomendación, al no haber nadie delante: el modelo no recibe las líneas por
debajo del suelo, el 200 es una constante en código y las marcas del PR 137 las puso Claude.
