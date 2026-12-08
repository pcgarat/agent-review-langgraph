# ADR-0063 — El nodo enseña sus herramientas y el sandbox

- **Estado:** Aceptado
- **Fecha:** 2026-12-08

Spec: [062](../iniciativas/archivo/062-acceso-del-nodo/spec.md). Enmienda la parte de
[ADR-0062](0062-ficha-de-la-review.md) que dejaba el panel derecho sin la lista
de herramientas. El gasto, la salida y la forma del grafo siguen como allí.

## Contexto

Con un nodo elegido, la ficha enseña cifras, lecturas, gasto y salida. No dice
a qué podía llamar ese nodo. En configuración, la ficha del rol enseña el
modelo y el texto, y tampoco el acceso. Quien opera tiene que abrir la ayuda o
acordarse de `review_tools_roles` y de `sandbox_enabled`.

El sandbox del runner, el de la comprobación del parche y el workspace de
lectura no son la misma cosa. Tratarlos como un sí único diría que el revisor
ejecuta.

## Decisión

1. **El nodo elegido enseña el acceso de aquella ejecución.** Herramientas y
   sandbox, además de las cifras. Las instrucciones no vuelven. Sin nodo, la
   ficha de la review no cambia.
2. **Manda el documento de arranque**, y los modelos fijados si existen. Una
   review ya empezada sin ese documento no se rellena con lo publicado ahora.
3. **Las herramientas son las que el código anuncia.** El revisor `llm` tiene
   `read_file`, `grep` y `list_dir`, y `read_diff` si el cupo por lote es mayor
   que 0, solo en las personas de `review_tools_roles`. El verificador tiene las
   tres de lectura y no `read_diff`. El corrector no tiene. Claude tiene
   `Read`, `Grep`, `Glob` y `Bash`.
4. **Sandbox es ejecución.** Claude corre dentro del sandbox del runner.
   El corrector tiene el sandbox cuando `sandbox_enabled` está encendido y su
   modelo iba a correr: ahí se comprueba el parche. El workspace de lectura no
   es ese acceso.
5. **Nodos enseña el cableado del borrador**, también con la ficha plegada. El
   selector de modelo no lo borra. `llm_reviewer_enabled` en falso sí quita el
   acceso de quien llama a un modelo.

## Consecuencias

- Una review anterior al historial del documento de arranque no puede decir las
  herramientas del revisor. El panel dice que no hay foto.
- La pantalla de lanzar usa el mismo detalle, así que el plan de un nodo enseña
  el mismo acceso con lo publicado.
- Si las personas del revisor no comparten lista, se pintan por separado. Si la
  comparten, una sola.

## Alternativas descartadas

- **Contar el workspace de lectura como sandbox.** El revisor y el verificador
  leen por el runner cuando está, y si no, por el VCS. No ejecutan. Un sí ahí
  mezclaría la lectura con la comprobación del parche.
- **Una sola lista para todo el revisor.** Con `review_tools_roles` a medias,
  diría que todas las personas leían o que ninguna lo hacía.
- **Rellenar con lo publicado ahora** cuando falta el arranque. La ficha
  atribuiría a aquella review un dial cambiado después.
