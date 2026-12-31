# ADR-0098 — Un tema protegido se reconoce por la palabra entera

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Precisa el [ADR-0009](0009-la-proteccion-manda-sobre-la-aprobacion.md) y el
[ADR-0091](0091-verdad-y-consecuencia.md). Sale de la
[099](../iniciativas/099-profundidad-y-verificador/spec.md).

## Contexto

Cuando el revisor no declara `protected_subject`, se deduce del texto. La pista se buscaba en
cualquier posición: «revalida» contiene `eval`, `--author` contiene `auth` y una ruta como
`/api/eval/push` marcaba el hallazgo entero. En el PR 137, eso convertía hallazgos corrientes en
temas protegidos.

La marca pesa mucho: el hallazgo se salta el filtro de `impact`, se publica aunque no se confirme
y nunca se arregla solo.

## Decisión

- **La pista casa con una palabra entera.** El guion, el guion bajo y el cambio a mayúscula
  separan palabras, así que `auth_token` y `authToken` siguen casando.
- **Las rutas y los nombres de fichero no cuentan.** Dicen dónde está el código, no de qué va. Un
  atributo (`request.auth`) o una lista con barras (`password/secret`) no son una ruta.
- **Los temas no cambian.** Se escriben las formas que antes casaban como trozo y son de verdad del
  tema: `unauthenticated`, `authz`, `bcrypt`, `api_key`.
- **Lo que declara el revisor sigue mandando.**

## Consecuencias

- Hay menos hallazgos protegidos por accidente, y los que lo son pasan por el mismo filtro que
  los demás.
- Un hallazgo que solo nombre el tema dentro de una ruta deja de marcarse. Las rutas delicadas se
  protegen con `never_auto_paths`, que no depende del texto.

## Alternativas descartadas

- **Quitar la deducción.** Un revisor que olvida declarar el tema dejaría un hallazgo de seguridad
  sin protección.
- **Añadir pistas en español.** Se probó: «clave», «sesión» o «permiso» salen en hallazgos que no
  tratan de eso y volvían a marcar de más.
