Última modificación: 2026-12-08 | Creado: 2026-12-08

# El nodo enseña sus herramientas y el sandbox

> **Estado:** implementada
>
> **Implementada:** 2026-12-08. El acceso del nodo vive en
> `escritorio/src/config/nodeAccess.ts` y en la ficha. La PR #90 está en `main`.

En la ficha de una review, al elegir un nodo, el panel derecho dice a qué
herramientas tenía acceso y si tenía el sandbox. La sección Nodos de
configuración dice lo mismo de cada rol.

Enmienda el criterio de [061](../061-ficha-de-la-review/spec.md) que quitaba la
lista de herramientas. Las instrucciones siguen fuera.
[ADR-0063](../../../adr/0063-acceso-del-nodo.md).

## Objetivo

Quien mira un nodo ve el acceso con el que corrió, no el texto que iba a
recibir el modelo. En configuración ve el acceso que ese rol tiene con los
diales de ahora.

## No-objetivos

- No se pintan `node_prompts`, la lente ni el sistema.
- No se cuenta el workspace de lectura como sandbox. El modelo no ejecuta ahí.
- No se inventa el acceso de una review ya empezada con lo publicado ahora, si
  no quedó el documento de arranque.
- No cambia el bucle, el CLI ni el dial `sandbox_enabled`.

## Decisiones

| Id | Decisión |
|---|---|
| D1 | Con un nodo elegido, el panel añade herramientas y sandbox a las cifras de [061](../061-ficha-de-la-review/spec.md). Sin nodo, la ficha de la review no cambia. |
| D2 | En una review manda el documento de arranque y, si existen, los modelos fijados. Sin ese documento, un nodo que ya empezó no copia lo publicado ahora. Alcance, fusión y el resto que nunca llama a un modelo dicen ninguna herramienta y sandbox no, aunque falte la foto. |
| D3 | Herramientas, tal como las anuncia el código. Revisor `llm`: `read_file`, `grep`, `list_dir` y `read_diff` si el cupo por lote es mayor que 0, solo en las personas de esa review que están en `review_tools_roles`. Si no comparten lista, una línea por persona. Verificador: las tres de lectura, sin `read_diff`, cuando su modelo iba a correr. Corrector: ninguna. Claude: `Read`, `Grep`, `Glob`, `Bash`. El resto: ninguna. |
| D4 | Sandbox es ejecución. Claude: sí, el del runner, siempre. Corrector: sí solo si `sandbox_enabled` y su modelo iba a correr; la frase dice que el parche se comprueba ahí. El resto: no. |
| D5 | En Nodos, cada ficha —también plegada— enseña el cableado del rol con el borrador. El selector de modelo no lo apaga: el interruptor de la ficha ya dice si corre. `llm_reviewer_enabled` en falso sí quita el acceso de quien llama a un modelo. En la review es la ejecución, no ese cableado: sin modelo fijado, el verificador y el corrector no tuvieron acceso. |

## Diseño

`graphNodeAccess` y `roleAccess` en `escritorio/src/config/nodeAccess.ts` son la
única lista. El panel derecho y la sección Nodos la pintan con
`NodeAccessView`. Una review en curso sin `launch` deja el acceso del revisor,
del verificador y del corrector en «No hay foto del arranque.».

## Riesgos

- Un arranque anterior a que el historial guarde el documento no puede decir
  las herramientas del revisor. Se dice que no hay foto, en vez de usar lo
  publicado ahora.
- Decir «sí» al sandbox del corrector cuando el dial está encendido y el modelo
  iba a correr no prueba que el parche llegara a comprobarse. Es el acceso, no
  el uso.

## Criterios de hecho

- Un revisor hecho con documento de arranque enseña las herramientas de esas
  personas, no las publicadas después.
- Sin ese documento, el revisor en curso no muestra `read_file`.
- Claude enseña `Read`, `Grep`, `Glob` y `Bash`, y el sandbox del runner. No
  hereda el bucle.
- El verificador no anuncia `read_diff`. El corrector no anuncia herramientas;
  el sandbox sale sí solo si el dial está encendido y el modelo iba a correr.
- En Nodos, un rol fuera de `review_tools_roles` dice ninguna, el verificador
  lista las tres de lectura y el corrector dice si el parche se comprueba en el
  sandbox.

## Preguntas abiertas

Ninguna.
