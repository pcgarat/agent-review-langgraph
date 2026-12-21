Última modificación: 2026-12-12 | Creado: 2026-12-12

# El informe de lo que se publica

> **Estado:** borrador

## Objetivo

Que cada hallazgo que entra en el comentario del PR se lea como un informe
corto, escrito para quien hizo el cambio. El título de cien caracteres y
`why_it_matters` están escritos para el esquema del revisor. `failure_scenario`,
que es la frase que cuenta la historia, el resumen ni lo pinta.

El informe lo escribe un nodo, sobre el conjunto que ya pasó el cupo de
[071](../071-comentario-con-cupo/spec.md), no uno por hallazgo y no sobre los
65. Redactar el ruido lo haría más convincente.

Dependencias: la 071 y la [073](../archivo/073-verificador-que-lee/spec.md)
implementadas. Sin el cupo, este nodo volvería a redactar la lista entera.
Sin el verificador, redactaría bien lo que no se ha comprobado. De la
[070](../archivo/070-admision-sin-adivinar/spec.md) solo hace falta la decisión 5: el
título y el cuerpo del PR en el estado.

Revisión del 2026-12-12. El borrador encargaba a este nodo descartar lo que
no se sostiene sin una premisa sobre código ausente, y hacerlo sin leer. En el
107 los falsos caían al leer `ReviewCard.tsx:291` o `trace.py:188`, no al
redactar. Ese descarte es trabajo del verificador, que lee, y pasa a la 073.
La fusión de repeticiones cercanas pasa a la 071 (decisión 7), que es
determinista. A este nodo le quedan la redacción, la fusión de lo que la 071
no junta y el descarte de lo que contradice el cuerpo del PR.

## No-objetivos

- Buscar defectos nuevos, cambiar severidad, fichero, línea, título,
  `why_it_matters` o `evidence`. El `Finding` queda igual. El matcher del
  gold set lee `merged`, no el comentario
  ([ADR-0025](../../adr/0025-matcher-del-gold-set-mide-el-defecto.md)).
- Darle herramientas. Lo que hay que leer para admitir o tirar un hallazgo lo
  lee el verificador de la 073. Este nodo redacta lo que ya pasó por él.
- Añadir una persona al fan-out. No es un revisor.
- Un pase distinto que solo fusione y otro que solo redacte. Es el mismo
  nodo y la misma llamada.
- Elegir el modelo de fábrica. El dial nace apagado.

## Decisiones

1. Un nodo `report`, solo en el grafo `llm`, entre `policy` y `hitl`. Ve la
   lista publicable sin `DROP` y después del cupo y la agrupación de la 071,
   con la misma función pura que usa `publish`. Una llamada para todo el
   conjunto. Va antes de `hitl` para que la persona decida sobre el texto que
   se publicará, y para que el editor no pueda tirar algo que una persona ya
   aprobó. Si la persona descarta uno y el cupo mete otro, ese otro sale con
   el texto de hoy.
   (Corregido el 2026-12-12: el borrador lo ponía en los dos grafos, entre
   `hitl` y `fix_dispatch`. El grafo `claude` no tiene `fix_dispatch`, va de
   `hitl` a `publish`, y su skill ya hace la síntesis: fusión por sentido y
   descenso al cubo blando.)
2. El rol es `editor`, al lado de `verifier`: entra en `ROLES`, no en
   `REVIEW_ROLES`, con dial `llm_model_editor`. Vacío o `off` y el nodo no
   llama al modelo: `publish` usa el texto de hoy. No comparte modelo con
   una persona encendida, la misma regla que el verificador.
3. La salida, por id, es un texto o un descarte con motivo. Un descarte no
   entra en el comentario ni en `fix_dispatch`. El `Finding` y su decisión
   de severidad siguen en `merged`, para la métrica, igual que un `DROP`.
4. Dos bloques de la 071 pueden compartir informe, cuando son el mismo hecho
   en ficheros distintos o lejos uno del otro. En el 107, la pausa con
   Eliminar y Relanzar habilitados salió desde `ReviewCommands.tsx:89`,
   `ReviewCommands.tsx:295` y `commands.py:182`. El nodo marca el repetido.
   En el comentario se pinta una vez. El recuento de la 071 cuenta bloques
   pintados, no hallazgos fundidos.
5. Si la llamada falla, `publish` usa el texto de hoy para toda la lista.
   Un fallo del redactor no se traga un P0 ni descarta el resto.
6. El texto publicado sustituye, en inline y en resumen, al título y a
   `why_it_matters`. Esas cadenas no se reescriben en el `Finding`.
7. Al aprobarse, un ADR nuevo describe el nodo y el rol. No sustituye al
   0006 ni al 0070.

## Diseño o contrato

Cada informe tiene cuatro frases y no pasa de 600 caracteres:

1. Qué ocurre, en lo que ve quien usa el sistema.
2. Dónde: el `fichero:línea` y la condición que está mal, con una cita que
   ya esté en `evidence` o en `failure_scenario`.
3. Por qué entra en este cambio. Una frase. Si no se sigue del diff que el
   nodo recibe, se omite: no se inventa.
4. Qué no se comprobó, solo cuando cambia la lectura. Si no, no está.

La llamada recibe, por hallazgo, id, severidad efectiva, fichero, línea,
título, `why_it_matters`, `failure_scenario`, las citas de `evidence` y las
del verificador (`verification_evidence`). Recibe también el título y la
descripción del PR, de las claves que deja `scope` (decisión 5 de la 070), y
los hunks de los ficheros que aparecen en el cupo. No recibe el diff entero:
en el 107 eran 2 400 líneas para redactar ocho párrafos. Nada más.

Se descarta el ítem, con motivo, cuando contradice una frase del cuerpo del
PR o de un documento que va en el diff. En el 107, cuatro hallazgos trataban
como defecto que Eliminar y Relanzar estén activos en pausa, que es lo que el
cuerpo del PR declara. Si el texto devuelto no cita el fichero o no nombra un
resultado observable, ese ítem se descarta igual: la comprobación es del
nodo, después del modelo, y no intenta leer la prosa más allá de esas dos
ausencias. Lo que depende de código ausente ya no es motivo de descarte aquí:
lo decide el verificador de la 073, que puede leerlo.

`publish` pinta el texto del informe. Sin informe (dial apagado o llamada
fallida), pinta lo de hoy. Las marcas inline siguen saliendo de
`_finding_id`, no del texto nuevo.

El término «informe» entra en `CONTEXT.md` al implementarse. Hasta entonces
no está en el glosario: el sistema todavía no lo tiene.

## Riesgos

- El modelo, pedido para redactar, puede hacer más convincente un hallazgo
  que el verificador dejó sin probar. Con `on_unverified: hold` (073) eso no
  llega al cupo. Con `degrade`, sí. El motivo de cada descarte queda en el
  estado para poder leer, en la ficha de esa review, por qué no se publicó.
- Puede que no haga falta. Con la agrupación de la 071 y el filtro de la
  073, lo que le queda a este nodo es redactar y juntar lo lejano. Hay que
  medirlo antes de implementarlo (ver Preguntas abiertas).
- Con el dial apagado el comentario no mejora. Es deliberado: encender el
  modelo es una decisión de operación, no un efecto de mergear el código.
- `fix_dispatch` deja de ver un hallazgo descartado. Con `max_autonomy` en
  `report` ese nodo ya no propone arreglos. Cuando la autonomía suba, un
  descarte del informe también frena el arreglo. Es lo que se quiere: no se
  repara en silencio lo que no se ha querido contar.
- El estado necesita una clave para el resultado (texto o descarte por id).
  Un `dict` de cadenas no pasa por `_STATE_TYPES`. Hace falta un modelo
  pequeño, como `verifications`, y registrarlo en el checkpointer.

## Criterios de hecho

- Con el dial apagado, el comentario de un grafo de prueba es el de hoy y
  no hay llamada al modelo.
- Con un modelo de prueba, cada hallazgo del cupo sale en el comentario con
  el texto del informe, y `title` y `why_it_matters` del `Finding` no
  cambian.
- Dos bloques de la 071 que el modelo marca como el mismo hecho se pintan
  una vez.
- Una respuesta que no cita el fichero, o que el modelo descarta por
  contradecir el cuerpo del PR, no se publica, no entra en `fix_dispatch`, y
  el hallazgo sigue en `merged`.
- El grafo `claude` no tiene el nodo. `report` va antes de `hitl` en el
  grafo `llm`, y una decisión humana `approved` no se descarta después.
- Una llamada que falla publica el texto de hoy, incluidos los P0.
- El informe no añade herramientas al protocolo del rol.
- El replay del revisor no cambia de huella por este nodo: la cola de la
  070 es otro corte. Un test de ensamblado del editor no entra en
  `prompt_fingerprint` de las personas.

## Preguntas abiertas

- **¿Sigue haciendo falta?** Con la 071 y la 073 implementadas, se mira el
  comentario de un PR grande. Si los bloques ya se leen bien con título y
  `why_it_matters`, y no quedan repeticiones entre ficheros, esta spec se
  retira y el número no se reutiliza.
- Qué modelo se asigna al dial cuando se encienda. Esta spec lo deja vacío.
- La plantilla de cuatro frases y el tope de 600 caracteres se cambian aquí,
  antes de aprobar, si al leerlos no cuentan lo que quieres leer en el PR.
