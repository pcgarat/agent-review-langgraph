# ADR-0047 — El sistema y el prompt de cada rol se publican desde el panel

- **Estado:** Aceptado
- **Fecha:** 2026-12-05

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
   unas instrucciones que pierden el marcador del contrato (`{max_findings}` y
   `"findings"`, `"verdict"`, `"start_line"`, `{base_sha}` y `/ce-code-review`)
   responde `400`.
2. El código sustituye `{max_findings}` con un reemplazo literal y después añade
   el payload. Al sistema publicado le concatena el protocolo de herramientas
   cuando el rol usa el bucle; el verificador, siempre. En el CLI, detrás del
   texto publicado va la frase que prohíbe un peer externo. El runner la aplica:
   recibe el texto en `POST /run` y no lee la base de datos.
3. El cambio entra al tomar el siguiente trabajo, como el resto de diales. El
   motor y los modelos de un hilo ya empezado siguen fijos
   ([ADR-0045](0045-lo-publicado-manda-en-cada-tramo.md)).
4. En el escritorio, la sección Nodos reúne el modelo (los diales que ya
   existían), los dos textos y una página de ayuda por rol con el recorrido de
   la llamada. Esa página es la explicación larga; los documentos vivos nombran
   el dial y enlazan aquí.

## Consecuencias

- De fábrica, el prompt ensamblado es el de antes. Una grabación de *replay*
  sigue casando hasta que se publica un texto distinto; a partir de ahí el
  *fingerprint* aborta, que es lo que pide ADR-0017.
- Un prompt que conserva el marcador y cambia el resto del esquema pasa el `400`.
  El parser tira la salida y la review puede quedar en cero hallazgos. Lo publica
  quien ya puede publicar la política y el perfil.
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
