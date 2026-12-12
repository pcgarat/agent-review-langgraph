Última modificación: 2026-12-12 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

- **068** [El defecto anclado es un hallazgo](068-el-defecto-anclado-es-hallazgo/spec.md).
  Spec implementada. La regrabación del 2026-12-12 acierta 12 de 13: entra
  `token-en-bitacora` y `transferencia-no-rastreada` se publica en otro fichero
  ([ADR-0070](../adr/0070-el-defecto-anclado-es-hallazgo.md)). Sin tareas
  abiertas. `l-nomina` sigue sin grabación.

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **069**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
