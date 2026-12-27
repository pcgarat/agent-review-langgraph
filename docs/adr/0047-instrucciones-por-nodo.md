# ADR-0047 — El sistema y el prompt de cada rol se publican desde el panel

- **Estado:** Aceptado
- **Fecha:** 2026-12-05
- **Matiz:** 2026-12-05. Los marcadores nombran los campos que lee el parser; el
  artefacto de Claude se reutiliza solo con la misma plantilla; el encabezado del
  verificador no le pide que refute.
- **Matiz:** 2026-12-08. En una persona el dial es la guía, no `system` e
  `instructions` ([ADR-0065](0065-la-hoja-por-capas.md)). El verificador, el
  corrector y `cli` siguen publicando los suyos. La ficha no los pinta.
- **Matiz:** 2026-12-27. Un lote cuyas entradas se descartan todas solo deja de
  contar como revisado si a todas les falta un campo que lee el parser (`title`,
  `why_it_matters` o `file`). Si alguna está completa y se descarta por caer fuera
  del diff, el modelo leyó el lote: cuenta como revisado y queda el aviso en el
  log y en el panel (088 AF41).

## Contexto

Cada rol que llama a un modelo tenía el sistema y el prefijo del prompt escritos
en el adaptador. Corrección, seguridad y arquitectura compartían el mismo texto:
el nombre del rol no entraba en la llamada. El modelo ya se elegía por rol
([ADR-0042](0042-motor-y-modelo-por-review.md)). El operador no podía cambiar qué
se le pide al modelo sin editar código, y al hacerlo el *fingerprint* de una
grabación dejaba de casar ([ADR-0017](0017-replay-determinista-con-fingerprint.md)).

El diff, el hallazgo, el fichero y el protocolo de herramientas no son texto de
configuración: los compone el código en cada llamada. El protocolo, además, es la
defensa de que lo servido por una herramienta es dato y no una instrucción.

## Decisión

1. Un dial documento `node_prompts` guarda, por rol, `system` e `instructions`.
   `cli` solo tiene `instructions`. La migración `0008` lo siembra con el texto
   que había en los adaptadores. Publicar un texto vacío, un rol desconocido o
   unas instrucciones que pierden el marcador del contrato responde `400`. En una
   persona son `{max_findings}`, `"findings"`, `"title"`, `"why_it_matters"` y
   `"file"`. En el verificador, `"verdict"` y los tres veredictos (`confirmed`,
   `refuted`, `unproven`). En el fixer, `"start_line"`. En el CLI, `{base_sha}` y
   `/ce-code-review`.
2. El código sustituye `{max_findings}` con un reemplazo literal y después añade
   el payload. Al sistema publicado le concatena el protocolo de herramientas
   cuando el rol usa el bucle; el verificador, siempre. El payload del verificador
   abre con `Hallazgo a verificar:`; la postura (refutar o no) vive solo en el
   texto publicado. En el CLI, detrás del texto publicado va la frase que prohíbe
   un peer externo. El runner la aplica: recibe el texto en `POST /run` y no lee
   la base de datos.
3. El cambio entra al tomar el siguiente trabajo, como el resto de diales. El
   artefacto de Claude se reutiliza solo si la plantilla con la que se llamó es
   la misma; uno anterior, sin esa marca, cuenta como la fábrica. El motor y los
   modelos de un hilo ya empezado siguen fijos
   ([ADR-0045](0045-lo-publicado-manda-en-cada-tramo.md)). Un lote cuyas entradas
   se descartan todas no cuenta como fichero revisado.
4. En el escritorio, la sección Nodos reúne el modelo (los diales que ya
   existían), los dos textos y una página de ayuda por rol con el recorrido de
   la llamada. Esa página es la explicación larga; los documentos vivos nombran
   el dial y enlazan aquí.

## Consecuencias

- De fábrica, el prompt ensamblado es el de antes. Una grabación de *replay*
  sigue casando hasta que se publica un texto distinto; a partir de ahí el
  *fingerprint* aborta, que es lo que pide ADR-0017.
- Un prompt tiene que nombrar los campos que el parser lee. Si aun así el modelo
  devuelve entradas que se tiran todas, el fichero no queda como revisado. Lo
  publica quien ya puede publicar la política y el perfil.
- El selector de modelo sale de «Motor» en el escritorio. El dial no cambia de
  nombre.

## Alternativas descartadas

- **Un solo texto de persona y un párrafo de enfoque por rol.** Menos deriva
  cuando el contrato cambia, y menos de lo que se pidió: cada rol tiene que
  poder llevar su propio sistema y su propio prompt.
- **Dejar editable el diff, el esquema entero sin marcador, o el protocolo de
  herramientas.** El primero se lleva el cambio que se está revisando. El
  segundo publica una review que parece limpia. El tercero permite borrar la
  regla de que el contenido servido es dato.
- **YAML genérico en la fila del formulario.** Las comillas y la indentación se
  comen un prompt. La ficha es un editor de los dos textos.
