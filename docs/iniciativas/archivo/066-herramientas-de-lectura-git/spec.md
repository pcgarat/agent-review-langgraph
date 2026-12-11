Última modificación: 2026-12-11 | Creado: 2026-12-07

# Herramientas de lectura git para las personas

> **Estado:** implementada
>
> **Implementada:** 2026-12-11. `blame`, `log` y `show` viven en
> `sandbox_runner/read_workspace.py`; el bucle las despacha en
> `adapters/tool_loop.py`. La PR #97 está en `main`.

Aprobada el 2026-12-07, con las preguntas cerradas según su recomendación.

Sale de la petición del 2026-12-07 que también originó la
[059](../059-capas-del-prompt/spec.md) y la
[065](../065-orquestador-de-la-skill/spec.md): si a un nodo le falta una
herramienta para hacer lo que hace la hoja de `ce-code-review`, se le añade.

La hoja de la skill lee con `Read`, `Grep`, `Glob` y comandos `git` de
lectura (`git blame`, `git log -1`, `git show`). La regla de procedencia de
la plantilla pide, cuando un hallazgo depende de la historia de la línea, una
evidencia `provenance: <shortsha> <autor> <fecha> - <asunto>` sacada de
`git blame` o `git log`. Hoy las personas con herramientas tienen
`read_file`, `grep`, `list_dir` y `read_diff`. No pueden saber si una línea
es de este PR o anterior, salvo comparando con `ref=base`.

## Objetivo

Las personas con herramientas y el verificador pueden preguntar de qué commit
viene una línea, qué commits del PR tocan un fichero y qué dice un commit del
PR. Lo responde el clon de lectura que ya existe en el `sandbox-runner`
([ADR-0018](../../../adr/0018-workspace-de-lectura-en-el-runner.md)), sin shell
y sin escritura.

## No-objetivos

- Una herramienta `glob`. `list_dir` ya acepta `glob` y `depth`
  (`CAP_DIR_GLOB` en `ports/context.py`). El protocolo dice que es el
  equivalente.
- Una herramienta `git_diff` por fichero. `read_diff` ya sirve páginas del
  diff de la review, y desde la [060](../../060-revision-por-tramos/spec.md)
  D13 ese diff sale del clon cuando la API del VCS no lo da. Dos
  herramientas para el mismo texto, con numeraciones que pueden no coincidir,
  confunden al modelo y a L0.
- Historia anterior al merge-base. El clon se queda como está.
- Un `Bash`, un binario `git` en el worker o un sandbox por persona.
- El texto de la hoja. Lo decide la 059; aquí solo se anuncian herramientas.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | **Tres herramientas nuevas.** `git_blame` (un rango de líneas de un fichero en `head`), `git_log` (los commits entre el merge-base y `head` que tocan un fichero) y `git_show` (mensaje y lista de ficheros de un commit de ese rango). Todas con tope de bytes y de líneas. | Es lo que la regla de procedencia de la hoja necesita. `git_show` de un fichero en otra revisión ya lo da `read_file` con `ref=base`. |
| D2 | **Una lectura HTTP del runner por herramienta, con argv cerrado.** El worker no ejecuta `git`. El runner valida la ruta, aplica la denegación y construye el argv, como hace con `read_file`. El token y el clon no salen del runner. | Es el patrón de ADR-0018. La lectura de `git diff` de la 060 D13 usa el mismo módulo del runner. |
| D3 | **La historia llega hasta el merge-base.** El clon baja `head` con `--depth 1` y profundiza hasta encontrar el merge-base. `git_blame` devuelve, para una línea que viene del borde, «anterior a este cambio (merge-base `<sha>`)», sin autor ni fecha. `git_log` y `git_show` no pasan del merge-base. | Es justo lo que necesita `pre_existing`: si la línea es del PR o anterior. Inventar autor y fecha a partir del commit del borde daría una procedencia falsa. |
| D4 | **Una capacidad por herramienta.** Cada una tiene su `CAP_*` en el puerto de contexto. Un lector sin runner (VCS, fixture) no las declara, y el protocolo solo anuncia las que el lector tiene. | Una herramienta anunciada que siempre falla gasta turnos. Sin runner, la persona sigue con lo de hoy. |
| D5 | **Las reciben los mismos roles que hoy reciben `read_file`.** Las personas de `review_tools_roles` y el verificador. Cada llamada cuenta en `tool_calls` y `bytes_served` como `read_file`. | El verificador es quien más necesita saber si una línea es anterior al PR. |
| D6 | **Lo servido es dato.** Un mensaje de commit lo escribe el autor del PR. Va dentro del mismo marco de `<tool_result>` que el contenido de un fichero, con la misma regla. | Es la vía más fácil para colar una instrucción en el prompt. |
| D7 | **Caché.** Para un `head` y un merge-base fijos, las tres respuestas son inmutables. `CachingReader` las cachea igual que `read_file`, con el mismo dial (`review_tools_io_cache`). | Varias personas preguntan por las mismas líneas. |

## Diseño

```mermaid
flowchart LR
    persona["persona o verificador"] -->|"tools: git_blame"| loop["bucle de herramientas"]
    loop --> reader["lector de contexto (CAP_GIT_BLAME)"]
    reader -->|HTTP| runner["sandbox-runner: clon bare en head"]
    runner -->|"git blame -L a,b -- ruta (argv cerrado)"| runner
    runner --> loop
```

Formato de `git_blame`, una línea por cada línea pedida:

```
42 a1b2c3d 2026-12-01 Ana   fix: valida la cuenta antes de buscar
43 ^merge  anterior a este cambio (merge-base 9f8e7d6)
```

## Riesgos

- **`git blame` de un fichero grande es lento.** Se pide por rango de
  líneas, con tope, y el runner aplica su timeout.
- **Un PR con historia reescrita.** Si el autor hace rebase, los commits del
  rango cambian entre pushes. La caché es por `head`, así que no mezcla.
- **El modelo pide procedencia de todo.** La plantilla ya dice que solo
  cuando el hallazgo depende de la historia. Los topes del bucle cortan el
  resto.

## Criterios de hecho

- `git_blame`, `git_log` y `git_show` leen el clon de lectura en `head`,
  respetan la denegación, no escriben y no reciben un argumento que no sea
  ruta, rango de líneas o sha del rango.
- Una línea anterior al merge-base sale como «anterior a este cambio», sin
  autor ni fecha.
- Un sha fuera del rango responde error, no el commit.
- Sin runner, las tres herramientas no se anuncian.
- El texto de un commit llega dentro de `<tool_result>`.
- El protocolo nombra `list_dir` con `glob` como equivalente de `Glob`.
- `docs/arquitectura.md` (puerto de contexto y runner) y `docs/operacion.md`
  §5 (endpoints del runner) al día. `make ci` en verde.

## Preguntas abiertas

Ninguna. Cerradas el 2026-12-07:

1. **Un fichero que `scope` apartó como ruido** (un lockfile, `vendor/**`) no
   se sirve. `read_diff` no lo sirve hoy, y se reabre si una review lo echa en
   falta.
2. **El clon no se profundiza bajo demanda.** Para un hallazgo basta con saber
   que la línea es anterior al cambio, y cada profundización es un `fetch` con
   el token.

## Alternativas descartadas

- **Dar `Bash` de lectura a las personas.** Un shell en el motor `llm` no
  tiene la jaula del CLI, y el clon y el token viven en el runner.
- **Un sandbox por persona.** El clon de lectura ya está en `head`. Otro
  contenedor por revisor duplica disco y no lee nada que ese clon no sirva.
- **Pasar una ruta de disco, como `full.diff`.** `read_file` solo ve objetos
  git del clon.
- **Un binario `git` en el proceso del worker.** El worker no tiene el clon
  ni la credencial.
- **`git_diff` por fichero, además de `read_diff`.** Ver no-objetivos.
