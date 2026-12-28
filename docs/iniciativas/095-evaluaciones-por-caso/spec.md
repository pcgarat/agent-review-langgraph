Última modificación: 2026-12-28 | Creado: 2026-12-28

# Evaluaciones por caso y por medición

> **Estado:** borrador

## Objetivo

Que en Evaluaciones se entre por lo que se quiere mirar: un **caso**, con sus fallos, sus
grabaciones y sus mediciones, o una **medición**, con el conjunto de los casos. Y que
decidir qué grabaciones provisionales se hacen oficiales no obligue a repetir el mismo
recorrido por cada caso.

### Qué falla hoy

| Problema | Dónde |
|---|---|
| El caso no tiene página. Lo suyo está repartido entre la tabla, la ficha de cada provisional y cada medición | `GoldsetCard`, `CandidateCard`, `EvalCard` |
| Decidir una provisional son varios paneles: abrirla, medirla, abrir la medición, buscar a mano con cuál compararla, volver y hacerla oficial. Tras un cambio de guía puede haber siete | `CandidateCard`, `EvalCard` |
| Un panel hace cuatro trabajos: catálogo, formulario de medir, lanzar reviews completas y subir la rama | `GoldsetCard` |
| **Lanzar reviews completas** gasta y no hace caso de los casos marcados en la tabla de encima | `GoldsetCard` |
| **Entero o por grupos** se ofrece y no puede dar resultado: ningún caso tiene su grabación | `GoldsetCard` |
| Una medición en marcha se pierde de vista al recargar o cerrar la pestaña, y la lista no se actualiza al acabar | `GoldsetCard`, `EvalNav` |
| Las grabaciones se llaman por su fichero (`recorded_grafo.json`) | `GoldsetCard`, `CandidateCard` |

### Por qué dos entradas y no solo el caso

«¿Me quedo esta grabación?» es una pregunta sobre un caso. «¿Ha mejorado la review?» es
sobre el conjunto: la prueba de regresión mira todos los casos, y la fiabilidad de un
revisor solo tiene sentido sumándolos (5 fallos como mínimo). Además, las grabaciones que
renueva un cambio tienen que entrar juntas. Con el caso como única puerta, esa decisión
serían siete visitas.

## No-objetivos

- Cambiar cómo se mide, se puntúa o se compara. El cotejo y `compare()` no se tocan.
- Cambiar lo que dice la ficha de una medición, salvo la tabla de D6.
- Volver a hacer oficial una grabación anterior desde el escritorio. Se recupera con
  `git revert`, como en la [093](../093-grabacion-oficial-medible/spec.md).
- Una gráfica de la nota a lo largo del tiempo. Mezcla cambios de código, de criterio y
  azar, e invita a quedarse con la grabación más bonita.
- Crear o editar casos, o enseñar los casos apartados.
- Quitar **Entero o por grupos** (`banco`) de la consola o de la API.

## Decisiones

Propuestas; se aprueban con la spec.

### Navegación

- **D1. Dos listas en el menú Evaluaciones: Casos y Mediciones.** Un selector arriba
  cambia de una a otra y recuerda la última. Se abre en **Casos**. Cada caso enseña nombre,
  tamaño, fallos encontrados, trampas y si tiene provisionales sin decidir.
- **D2. Un panel de caso que sigue a la lista,** como la ficha de Review. «Abrir aparte»
  crea una pestaña `case:<nombre>`. Así no se acumula una pestaña por clic.
- **D3. La provisional deja de tener panel propio.** Se despliega en la página de su caso,
  con la diferencia y las acciones de hoy. Los enlaces a `gr-…` abren el caso con esa
  provisional desplegada.

### Página de caso

- **D4. Tres bloques, en este orden, sin pestañas internas.**
  1. **Cómo va.** Una fila por fallo y por trampa, con lo que pasó en la última medición
     válida con las oficiales y su motivo. Dice qué medición es y su fecha.
  2. **Grabaciones,** separadas por para qué sirven: **Grafo entero**, **Un solo revisor**
     y **Completa**. Son series distintas y no se mezclan. En cada una, la oficial, las
     provisionales y las oficiales anteriores plegadas. El nombre del fichero queda en el
     *tooltip*.
  3. **Mediciones de este caso,** con el resultado del caso, no el de la medición entera.
- **D5. La provisional llega ya comparada.** Al lado de la oficial salen los fallos
  encontrados, las trampas y el veredicto de `compare()`, leídos de mediciones guardadas:
  `web` no mide para esto. Si falta la de la provisional, el botón es **Medir**, que es
  gratis. Si la oficial ya no se puede medir, que es lo normal al regrabar, se usa su
  última medición válida, y se dice que es de antes del cambio.

### Decidir en bloque

- **D6. La medición de «Grabar de nuevo» enseña sus provisionales.** Una tabla con una fila
  por caso: oficial, provisional, veredicto y si se puede hacer oficial. **Hacer oficiales
  las seleccionadas** actúa sobre las marcadas. Ninguna sale marcada: hacer oficial es una
  decisión, no el paso siguiente. El grupo sale de `run_id`, que ya comparten.
- **D7. Un solo commit para el grupo, o ninguno.** Primero se comprueban todas con lo de
  la 093. Si una no vale, no se escribe ninguna y se dice cuál. Si falla a mitad, los
  ficheros vuelven a como estaban. Enmienda el
  [ADR-0082](../../adr/0082-hacer-oficial-desde-el-escritorio.md), que fija un commit por
  fichero; va en un ADR nuevo. El límite de rutas no cambia: solo
  `tests/eval/gold/<caso>/recorded*.json`.
- **D8. El menú avisa de lo pendiente.** «N provisionales sin decidir» lleva a la última
  medición que las dejó. Cuenta las que no son oficiales, son posteriores a la oficial de
  su serie y no han caducado. Sin esa regla contaría para siempre las descartadas. Si la
  oficial no salió de una provisional, no se sabe su fecha y cuentan solo las de la última
  medición que grabó esa serie.

### Medir

- **D9. Medir es un cajón lateral,** que se abre desde el menú, desde un caso (con ese caso
  elegido) y desde una medición (con los suyos). La tabla deja de ser parte del formulario.
- **D10. El formulario enseña lo que se usa.** **Con grabación**, **Con el modelo real** y
  **Grabar de nuevo**. En «Avanzado», **Un solo revisor** con sus casillas y **Terminar con
  error si hay errores graves**. **Entero o por grupos** sale del escritorio. Elegir una
  provisional también: se mide desde su caso.
- **D11. Reviews completas, solo en la pestaña Lanzar,** que ya tiene el botón «Lanzar los
  casos de prueba». En Evaluaciones queda un enlace.
- **D12. La medición en marcha se ve en el menú** y sobrevive a recargar. Al acabar, las
  listas se actualizan solas.
- **D13. Subir la rama es un aviso del menú,** visible si hay commits sin subir. El
  diálogo y sus comprobaciones no cambian.

### Historial de oficiales

- **D14. El historial sale de git, a través de `stack-status`,** que es quien ve el repo.
  Enseña fecha, commit, autor y mensaje: por qué cambió. Postgres añade la provisional de
  la que salió, si la hubo. Es de solo lectura.
- **D15. Cada medición guarda la huella del contenido de la grabación que usó,** por caso.
  Sin ella no se puede decir qué nota sacó cada oficial. Las mediciones de antes no la
  tienen: su oficial sale «sin nota», no con una supuesta.

## Diseño o contrato

```
EVALUACIONES        [Medir…]  │ m-pedido · M · 3 fallos, 3 trampas    [Medir este caso]
[ Casos | Mediciones ]        │
                              │ CÓMO VA    última medición con las oficiales
⚠ 7 provisionales sin         │  ✓ iva-sin-escala         encontrado
  decidir          [Revisar]  │  ✗ etiqueta-en-centimos   cayó en la trampa
                              │
s-reembolso  1/1              │ GRABACIONES  [Grafo entero | Un solo revisor | Completa]
m-pedido     3/3  2 trampas ● │  Oficial       27 dic   3/3 · 2 trampas
l-despensa   3/4  1 trampa    │  Provisional   28 dic   3/3 · 1 trampa   Mejora
l-nomina     7/7  3 trampas   │     [Ver diferencia]  [Hacerla oficial]
                              │  ▸ Oficiales anteriores (2)
● provisional sin decidir     │
                              │ MEDICIONES DE ESTE CASO
```

Las cifras son de ejemplo.

| Ruta | Qué cambia |
|---|---|
| `GET /api/goldset` | Cada caso añade su última medición válida con las oficiales (`run_id`, fecha, encontrados y trampas) y cuántas provisionales tiene sin decidir |
| `GET /api/goldset/{case}` | Nueva. Anotaciones (`id`, tipo, dificultad, severidad, revisor, fichero, línea y `why`), grabaciones por serie, provisionales con su comparación y mediciones del caso. Sin el diff ni los `match` |
| `GET /api/goldset/{case}/history` | Nueva. Los commits de cada `recorded*.json`, pedidos a `stack-status` |
| `POST /api/eval/candidates/promote` | Nueva. Lista de `gr-…` y `confirm`. `409` con el motivo de cada una que no valga; no escribe ninguna. La ruta de una sola se queda |
| `GET /api/eval/jobs` | Nueva. Los trabajos en cola o corriendo |

Si Postgres o `stack-status` no responden, la página de caso sale con lo que hay en los
ficheros y dice qué falta.

Los paneles `goldset` y `candidate` desaparecen y entra `case`. Una disposición guardada
con los viejos tiene que cargar o caer a la de defecto, sin panel roto.

### Cortes

1. **Estructura** (D1–D5, D9–D13). No cambia cómo se escribe nada.
2. **Decidir en bloque** (D6–D8), con su ADR.
3. **Historial** (D14 y D15). Va el último: es lo más caro y lo que menos ayuda a decidir.

D15 se puede adelantar al primer corte: las mediciones empiezan a servir para el historial
desde el día en que guardan la huella.

## Riesgos

- **El caso tapa el conjunto.** Con Casos por defecto se puede acabar afinando para uno.
  Defensa: «Cómo va» enlaza a su medición entera, y el veredicto por revisor solo sale en
  la medición.
- **Comparar con una oficial caducada.** Parte de la diferencia es el cambio y parte es
  azar. D5 lo dice en pantalla, y el veredicto ayuda pero no decide.
- **Decidir en bloque sin mirar.** Por eso ninguna sale marcada (D6).
- **La medición de la oficial se podó.** Se guardan las últimas 100 (`RUN_CAP`). Sale «sin
  nota» y se ofrece medir.
- **Mucha ayuda que rehacer.** Cuatro páginas de pantalla y las guías que nombran botones.
  Se cambian en el mismo corte que la pantalla.

## Criterios de hecho

- Desde el menú se llega a un caso con un clic, y ahí se ven sus fallos y trampas con lo
  que pasó, sus grabaciones por serie y sus mediciones.
- Una provisional recién grabada se compara con la oficial y se hace oficial sin salir de
  la página de su caso.
- Tras grabar los siete casos, se hacen oficiales desde una sola pantalla y con un solo
  commit. Si una no se puede medir, no se escribe ninguna y se lee cuál.
- Al recargar con una medición en marcha, sigue a la vista; al acabar, aparece en la lista.
- Ninguna acción que gasta está junto a una selección que no respeta.
- Con Postgres o `stack-status` parados, la página de caso carga y dice qué falta.
- Todo se puede hacer con teclado, y se ve bien en claro, en oscuro y a 1280×720.
- La ayuda, `CONTEXT.md` y los documentos vivos describen el resultado; `make ci` en verde.

## Preguntas abiertas

Ninguna bloquea el borrador. Cada una lleva la respuesta que se propone.

1. **¿Se abre en Casos o en Mediciones?** Propuesta: en Casos (D1). Quien viene de afinar
   el grafo suele querer la última medición, y por eso se recuerda la última elegida.
2. **¿Un commit por grupo o uno por grabación?** Propuesta: uno (D7). Las grabaciones de un
   cambio no valen por separado, y así se revierten juntas.
3. **¿Se adelanta D15 al primer corte?** Propuesta: sí. Cuesta poco, y cada medición hecha
   antes se queda sin poder contar en el historial.

## Dependencias

- Va después de la [093](../093-grabacion-oficial-medible/spec.md). D6 y D7 usan su
  comprobación (OM1, OM3), y la ficha que cambia en OM6 es la que aquí pasa a la página de
  caso: conviene hacerla como un componente que se pueda mover.
- La 094 (avisar cuando hay que sustituir una oficial), en borrador, pone sus etiquetas en
  la tabla de **Casos de prueba** y abre Medir relleno. Si entra antes, este cambio las
  lleva a la página de caso y al cajón; si entra después, ya las coloca ahí. También guarda
  el modelo en la grabación, que el historial podrá enseñar.
- La [090](../090-analista-desde-el-escritorio/spec.md) pone «Mejorar con Claude» en la
  ficha de la medición, que se queda.
