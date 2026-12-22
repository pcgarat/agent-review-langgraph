# ADR-0065 — La persona recibe la hoja por capas y la ficha edita la guía

- **Estado:** Sustituido por [ADR-0076](0076-lo-comun-primero-y-la-guia-al-final.md)
- **Fecha:** 2026-12-08

Spec: [059](../iniciativas/archivo/059-capas-del-prompt/spec.md) (D1, D2, D4, D7, D9).
Sustituye a [ADR-0055](0055-la-ficha-edita-la-lente.md) y a lo que quedaba
vigente de [ADR-0050](0050-la-ficha-edita-la-persona.md): el documento `persona`
del verificador, el corrector y `cli`. [ADR-0047](0047-instrucciones-por-nodo.md)
sigue: el panel publica el texto; cambia qué capas son del dial.
[ADR-0033](0033-skill-fuera-del-nucleo.md) no se toca: el grafo no ejecuta el
markdown de la skill, lo pega.

## Contexto

Desde ADR-0055, la ficha de cada persona editaba la lente y el modelo la
recibía detrás de un `system` corto. El resto de la hoja de `ce-code-review`
(calibración, alcance, esquema) no viajaba, y el contrato iba en el mensaje de
usuario. El verificador, el corrector y `cli` seguían ADR-0050: la ficha
editaba un `persona` que el modelo no recibía.

## Decisión

1. **Seis capas, en este orden.** `assemble_prompt` devuelve `PromptSection`
   (nombre, dueño, canal, texto). El worker concatena por canal y se salta la
   capa vacía. En el sistema: guía (`dial`), normas (`skill`), contrato
   (`codigo`) y protocolo (`codigo`). En el usuario: contexto y material, los
   dos `codigo`. La vista de la ficha, los tests y el worker usan esa lista.
2. **Las normas y el contrato salen de la skill, con parches con ancla.** Las
   normas son la primera línea de la plantilla, `<calibration>` y
   `diff-scope.md` dentro de `<scope-rules>`. El contrato es `<output-contract>`
   ya parcheado, el esquema y una cola del código. Cada parche es un tramo
   literal de `subagent-template.md`, de la frase de inicio a la de fin, y
   tiene que aparecer exactamente una vez. Los seis tramos y sus sustitutos
   están en el plan de la 059 y en el manifiesto. La cola añade el español de
   los cuatro campos de prosa, `failure_scenario` en P0–P2, `context_scope`
   opcional, la numeración del diff y el tope de hallazgos, y le dice al modelo
   que manda si choca con el extracto. Desde el 2026-12-12 la cola también dice
   cuándo un defecto anclado es un hallazgo y no una nota
   ([ADR-0070](0070-el-defecto-anclado-es-hallazgo.md)). `validate_manifest` recorre el
   manifiesto al arrancar el worker y `web`: si falta un fichero, una etiqueta
   o un tramo no está una sola vez, el proceso no arranca.
3. **La ficha de una persona edita solo la guía.** La clave es `guide`, no
   vacía, con tope de 32 000 caracteres. Publicar `system`, `lens`,
   `instructions` o `persona` en una persona responde 400. La fábrica es el
   fichero del rol; la de `arch` es `src/agent_review/personas/arch.md`.
   «Restaurar valores» copia el fichero. La guía no decide si la persona entra:
   eso sigue siendo la puerta de entrada.
4. **La migración `0019` (`guia_de_cada_persona`) siembra `guide` con el
   fichero** y quita `system`, `lens` e `instructions`. Si alguno no era el de
   fábrica, lo deja en el log: dejan de viajar y el documento anterior queda en
   el historial. Quita `persona` del verificador, el corrector y `cli`. El
   cargador convierte con `upgrade_to_guide` un documento restaurado del
   historial: si ya hay guía, se queda; si no, la guía es el fichero.
5. **Verificador, corrector y `cli`.** Su `system` y sus `instructions` siguen
   en el dial y el modelo los recibe (`cli` solo tiene `instructions`).
   Publicar `persona` responde 400. Un documento antiguo que la traiga se carga
   sin ella. Su markdown pasa a la ayuda del nodo, de solo lectura. El prompt
   que reciben no cambia por esta decisión. La ficha no pinta esos dos textos.

## Consecuencias

- Editar la guía cambia la siguiente review y el fingerprint
  ([ADR-0017](0017-replay-determinista-con-fingerprint.md)). Cambiar un byte de
  un fichero de `references/` que la hoja pega hace lo mismo. Las grabaciones
  de personas dejan de reproducirse: se regraban al aceptar la medida de la
  059, no antes.
- La imagen anterior no entiende `guide` y la nueva rechaza las claves viejas.
  Antes de que esta imagen aplique `0019`, el `web` y el `worker` de la
  anterior tienen que estar parados, como con `0011` y `0015`. Un escritorio
  anterior, que reenvía `lens` o `persona`, recibe 400.
- La imagen lleva `references/` entero en `/app/ce-code-review/references`, en
  la etapa `escritorio-build` y en la etapa `app`. La vista
  (`POST /api/config/node-prompts/{rol}/preview`) pide las secciones con la
  guía en borrador, no guarda nada y basta la sesión de lector.
- Una guía editada puede contradecir el contrato. Los parches solo cubren los
  ficheros de la skill. La vista lo enseña; no lo impide.
- Un volcado de la skill que mueva una frase impide arrancar. El arreglo es
  actualizar el tramo en el plan y en el manifiesto, en el mismo cambio que la
  imagen.

## Alternativas descartadas

- **Pegar la plantilla entera y que gane una cola fija.** El modelo recibiría
  órdenes contrarias sobre el artefacto, el retorno y las herramientas.
- **Una plantilla propia que copie los bloques útiles.** Pierde la rúbrica y el
  catálogo de falsos positivos en cada volcado de la skill.
- **Mantener `system`, `lens` e `instructions` junto a la guía.** Serían campos
  que no viajan, el fallo que corrigió ADR-0055.
- **Un dial para elegir entre la lente corta y la hoja.** Mantiene dos formas
  vivas. La comparación se hace en la rama, antes de mergear.
- **Decirle al modelo que lea el fichero.** El fichero no está en el checkout
  que abre `read_file`, y la skill tampoco lo hace así: el padre pega el texto.
