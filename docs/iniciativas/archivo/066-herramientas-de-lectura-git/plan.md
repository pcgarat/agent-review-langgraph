Última modificación: 2026-12-11 | Creado: 2026-12-07

# Plan: herramientas de lectura git

## Overview

Las personas con herramientas y el verificador ganan `git_blame`, `git_log` y
`git_show` sobre el clon de lectura del `sandbox-runner`
([spec](spec.md)). El worker no ejecuta `git`. Sin runner, las tres no se
anuncian y la review sigue como hoy.

No depende de la 059 ni de la 065. El protocolo las nombra en el mismo sitio
donde hoy se nombran `read_file` y `list_dir`; cuando la 059 mueva ese
protocolo a una capa, estas líneas viajan con él.

## Decisiones de implementación

- **El runner construye el argv.** Tres métodos en `ReadWorkspace`, al lado de
  `show` y `grep`. La ruta pasa por la misma validación y la misma denegación
  que `read_file`. El rango y el sha son enteros y un sha del propio clon; no
  hay un argumento libre que acabe en el argv.
- **Historia.** El clon ya profundiza hasta el merge-base
  (`deepen_to_merge_base`). No se pide más. Si no hay merge-base, las tres
  responden que no hay base, igual que hoy `ref=base`, y no inventan historia.
- **`git blame -L a,b --porcelain base..HEAD -- ruta`.** Culpar solo `HEAD`
  atribuye un ancestro del merge-base si ese commit sigue en el clon. El rango
  marca `boundary` esas líneas. Una línea cuya cabecera porcelain lleva
  `boundary`, o cuyo sha es el merge-base, se renderiza
  `anterior a este cambio (merge-base <sha>)`, sin autor ni fecha. El resto:
  número, sha corto, fecha, autor y la primera línea del asunto. Tope de 40
  líneas por llamada y de bytes, el de `read_file`.
- **`git log --format` entre el merge-base y `HEAD`, con `-- ruta`.** Tope de
  20 commits. No se usa `A..B` con un sha que el modelo haya escrito.
- **`git show` solo de un sha de ese rango.** Mensaje y lista de ficheros, sin
  el parche. Las rutas vetadas no salen en esa lista. Un sha de fuera responde
  error y no el commit.
- **HTTP, como las lecturas de hoy.** `GET /workspaces/{id}/blame`,
  `GET /workspaces/{id}/log` y `GET /workspaces/{id}/commit`, con query. El
  workspace se abre igual que para `read_file`.
- **Capacidades.** `git.blame`, `git.log` y `git.show` en `ports/context.py`.
  Solo las anuncia el lector del runner. El de VCS y el fixture no. El
  protocolo del bucle añade la línea de cada una solo si el lector la tiene.
- **Caché.** `CachingReader` cachea las tres con la misma clave que ya usa
  `read_file` (ruta, rango o sha, `head` y merge-base). Mismo dial
  `review_tools_io_cache`. `grep` y `list_dir` siguen sin caché.
- **Cuenta.** Cada llamada suma `tool_calls` y `bytes_served` como
  `read_file`. El texto sale dentro de `<tool_result>`.
- **`list_dir`.** Su línea del protocolo dice que `glob` y `depth` son el
  equivalente de `Glob`. No hay herramienta nueva.
- **Sin dial nuevo y sin migración.** Quien ya tiene herramientas las recibe.

## Orden y dependencias

```mermaid
flowchart LR
  R["1. Runner: blame, log, show"] --> P["2. Puerto, adaptador y caché"]
  P --> B["3. Bucle y protocolo"]
  B --> D["4. Documentos"]
```

1. Los tres métodos y sus endpoints, con un repositorio git de prueba. El
   grafo no cambia.
2. El puerto, el adaptador HTTP y la caché. Todavía nadie las pide.
3. El bucle las despacha y el protocolo las anuncia.
4. `docs/arquitectura.md` y `docs/operacion.md` §5.

## Checkpoints

- Tras 1: una línea del merge-base sale como «anterior a este cambio»; un sha
  de fuera no se muestra; una ruta denegada no se lee.
- Tras 3: sin runner, el protocolo no nombra las tres. Con runner, una llamada
  cuenta en `tool_calls` y el texto va en `<tool_result>`.
- Final: `make ci` y `make docs-check` en verde.

## Riesgos

- **`git blame` de un fichero grande.** El rango tiene tope y el runner ya
  tiene timeout.
- **Un runner viejo.** No anuncia las capacidades, así que el protocolo no las
  ofrece. Una petición igual responde error, no se ignora.
- **Un mensaje de commit con instrucciones.** Viaja como dato, dentro de
  `<tool_result>`, con la regla que ya tiene el bucle.
