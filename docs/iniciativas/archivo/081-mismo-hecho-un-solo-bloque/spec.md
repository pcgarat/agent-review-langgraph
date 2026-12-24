Última modificación: 2026-12-24 | Creado: 2026-12-23

# El mismo hecho ocupa un solo sitio del cupo

> **Estado:** implementada (2026-12-24, PR #134)
>
> **Implementada:** 2026-12-24, con el PR #134. La clave del título y la unión
> viven en `ranking.quota`; la cabecera, en `_summary_count`. El checkpointer
> de CU14 no estaba en esta máquina: la remedición usa los títulos publicados
> de las cuatro reviews `llm` del 22-12 en el PR 107.

## Objetivo

Que un mismo defecto, dicho con el mismo título desde varios sitios del mismo
fichero, ocupe un solo sitio del cupo del comentario
([071](../071-comentario-con-cupo/spec.md),
[ADR-0077](../../../adr/0077-el-resumen-publica-un-cupo.md)).

La 071 junta solo las anclas a cinco líneas o menos del mismo fichero, y aceptó
el riesgo de que el mismo hecho en sitios lejanos ocupara varios bloques. Su
tarea CU14 lo midió el 2026-12-23: se volvió a pintar el comentario de las cinco
reviews `llm` del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
guardadas en el checkpointer, con el código de la 071 y sin publicar nada.

- En 3 de las 5, una tesis ocupa dos o tres de los ocho sitios.
- `medida-080-4`: «el encaje no se repite» sale en `GraphCanvas.tsx:309`, `:320`
  y `:333`. Son tres de ocho sitios para un solo efecto.
- `medida-080-3`: la misma tesis del encaje, en `GraphCanvas.tsx:309` y `:333`.
- `medida-080-1`: «el menú contextual no se cierra al hacer scroll ni al
  redimensionar» en `ReviewCard.tsx:251` y `:355`, con títulos casi idénticos.

El comentario se lee (como mucho 8 viñetas y unos 4000 caracteres), pero esos
sitios repetidos echan del cupo a otros hallazgos.

Los títulos publicados de esas reviews, leídos el 2026-12-24 en el PR 107,
separan dos casos. En `medida-080-1` los dos títulos del menú solo cambian
«o» por «ni al». En `medida-080-3` y `medida-080-4` los títulos del encaje
nombran causas distintas: cambiar de ficha, borrar la traza, medir el nodo
después. Juntarlos por el efecto escondería esas causas detrás de «y N más».

## No-objetivos

- Tocar `merged` o el criterio de merge de
  [ADR-0014](../../../adr/0014-criterio-de-merge-entre-personas.md). Como en la 071,
  la agrupación es solo de pintado.
- Un nodo con modelo que redacte o funda por sentido. Era la 072, retirada el
  2026-12-22.
- Cambiar el tamaño del cupo (8) o el tope de inline.
- Juntar el mismo efecto cuando los títulos nombran causas distintas. Los
  avisos del encaje de `medida-080-3` y `medida-080-4` siguen en bloques
  distintos.
- Juntar hallazgos de ficheros distintos. La pausa con Eliminar y Relanzar
  habilitados, que en el 107 salió en `ReviewCommands.tsx` y en `commands.py`,
  sigue en dos sitios. La línea «y N más» nombra líneas, no ficheros.
- Cambiar `ranking.blocks`. La 073 ordena candidatos con esos bloques de
  cercanía; el título igual solo entra en el cupo del comentario.

## Decisiones

Tomadas el 2026-12-24.

1. **Señal.** Dos hallazgos del mismo fichero son el mismo título cuando,
   normalizados, dejan la misma tupla de palabras y esa tupla tiene al menos
   tres. La normalización pasa a minúsculas, quita tildes, cambia por espacio
   todo lo que no es letra ni dígito, y tira esta lista cerrada: `el`, `la`,
   `los`, `las`, `un`, `una`, `unos`, `unas`, `de`, `del`, `al`, `a`, `en`,
   `y`, `o`, `u`, `e`, `ni`, `se`, `su`, `sus`, `por`, `para`, `con`, `que`,
   `es`, `son`, `lo`, `le`, `les`, `como`, `mas`, `si`, `ya`. Se conservan
   `no`, `sin` y `nunca`. No hay umbral de parecido ni se mira
   `why_it_matters`, la evidencia ni `failure_scenario`.
2. **Dónde se junta.** Solo dentro del mismo fichero, y solo en
   `ranking.quota`. Primero se forman los bloques de cercanía de hoy. Después
   se unen los bloques del mismo fichero en los que algún miembro de uno y
   algún miembro de otro tienen el mismo título. La unión es transitiva y no
   depende del orden de entrada. Un bloque de cercanía no se parte: si ya
   mezclaba dos tesis, siguen juntas, como aceptó la 071.
3. **Rótulo de la cabecera.** «N sin verificar» cuenta las decisiones
   `gate:hold`: el verificador leyó y no sostuvo el hallazgo, y el hallazgo no
   se publica. Las líneas de «Presupuesto» siguen diciendo «sin verificar»
   porque ahí el verificador no pudo leer y el hallazgo sí se publica,
   degradado. La cabecera pasa a «1 retenido» o «N retenidos». El cero sigue
   sin escribirse.

## Diseño o contrato

`ranking.blocks` no cambia. `ranking.quota` agrupa primero por cercanía, une
después los bloques del mismo fichero que comparten un título según la
decisión 1, y ordena y corta como hoy. Las personas del bloque unido son la
unión de las de sus miembros. La cabeza sigue siendo el más grave de los que
pueden publicarse enteros. El bloque unido se pinta como hoy: cabeza y «y N
más en las líneas …».

La función sigue siendo pura y determinista: las mismas entradas dan los
mismos bloques en el mismo orden.

`_summary_count` escribe «retenido» o «retenidos» en lugar de «sin verificar».
`_budget_lines` no cambia.

Al implementar, el matiz entra en
[ADR-0077](../../../adr/0077-el-resumen-publica-un-cupo.md) (el bloque del cupo
también une el mismo título) y en
[ADR-0074](../../../adr/0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md)
(el recuento dice «retenidos»). Los documentos vivos que hoy dicen «sin
verificar» para `gate:hold` pasan a «retenidos»: la fila de `publish` en
`docs/arquitectura.md` y «Cupo del comentario» en `CONTEXT.md`.

La regla se contrastó el 2026-12-24 con los títulos publicados de las reviews
del PR 107, no releyendo el checkpointer. En esas seis reviews, el único par
del mismo fichero a más de cinco líneas con la misma tupla es el del menú de
`medida-080-1` (`ReviewCard.tsx:251` y `:355`). Los títulos del encaje no
coinciden. El criterio de hecho se vuelve a medir sobre los estados de CU14
cuando existan en el checkpointer; si un título de entonces no está en el
comentario publicado, manda el estado.

## Riesgos

- Dos defectos distintos a los que el modelo puso el mismo título ocupan un
  solo sitio. El otro sigue nombrado en «y N más». Es el mismo tipo de coste
  que la 071 aceptó con la cercanía.
- Un bloque de cercanía que ya mezclaba dos tesis puede absorber un bloque
  lejano porque uno de sus miembros comparte título. En `medida-080-1`, la
  línea 251 ya juntaba «no se cierra» y «queda fuera de la ventana»; al unir
  la 355, las dos tesis del menú siguen en un solo sitio. Se acepta: partir
  el bloque de cercanía contradiría la 071.
- El mismo efecto con títulos distintos sigue ocupando varios sitios. Es el
  coste de no juntar por sentido.
- Un criterio por fichero no junta el mismo hecho entre ficheros. Se acepta
  en esta iniciativa.

## Criterios de hecho

- Con los hallazgos de `medida-080-1`, los dos títulos del menú que no se
  cierra (`ReviewCard.tsx:251` y `:355`) ocupan un solo bloque del cupo.
- Los títulos del encaje de `medida-080-3` y `medida-080-4` siguen en bloques
  distintos.
- Dos títulos del mismo fichero cuya tupla normalizada difiere, y cuyas anclas
  distan más de cinco líneas, siguen en bloques distintos.
- La cercanía de cinco líneas sigue juntando lo que junta hoy, digan lo que
  digan los títulos.
- Hallazgos de ficheros distintos nunca se juntan por el título.
- Dos corridas iguales publican los mismos bloques en el mismo orden.
- La cabecera dice «1 retenido» o «N retenidos» para las decisiones
  `gate:hold`, y no dice «sin verificar» por ese recuento. Las líneas de
  «Presupuesto» siguen diciendo «sin verificar».

## Preguntas abiertas

Ninguna. Las tres se cerraron el 2026-12-24: títulos iguales tras normalizar,
solo el mismo fichero, y el rótulo de la cabecera entra en esta iniciativa.
La spec se aprobó el mismo día. El código quedó el 2026-12-24.
