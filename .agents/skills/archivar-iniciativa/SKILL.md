---
name: archivar-iniciativa
description: "Invoke when a PR has been merged and its initiative must be closed: confirms the merge is an ancestor of main, checks the closing gate (spec implementada, todo sin tareas abiertas, documentos vivos al día), moves docs/iniciativas/NNN-slug to archivo/ with git mv, repairs the relative links and the index, and leaves make docs-check green. Triggers: 'archiva la NNN', 'ya se mergeó la PR de la NNN', 'cierra y archiva la iniciativa'."
---

# Archivar una iniciativa ya mergeada

El ciclo de vida normativo está en `.agents/rules/documentacion.md` §4. Esta skill
lo ejecuta sobre una iniciativa concreta; no reescribe la regla ni la interpreta a
la ligera: si el paso 3 falla, no se mueve nada.

## 0. Cuándo se usa

- La PR de la iniciativa está **mergeada**, no abierta ni cerrada sin merge.
- Alguien pide archive: «archiva la 033», «ha entrado la PR de la 034».

No se usa para un ADR (nunca se mueven; si cambian, se sustituyen), ni para una
iniciativa en `borrador`, ni para trabajo que solo vive en una rama.

## 1. Confirmar el merge antes de tocar nada

Con PR:

```bash
git fetch origin --quiet
gh pr view <n> --json state,mergedAt,mergeCommit,headRefName,title
git merge-base --is-ancestor <mergeCommit> origin/main && echo "en main"
```

Sin PR conocido, o cuando el mergeCommit no resuelve, la prueba es el árbol de
`main`:

```bash
git fetch origin --quiet
git ls-tree -r --name-only origin/main | rg "docs/iniciativas/NNN-slug/"
git log --oneline origin/main -- docs/iniciativas/NNN-slug/
```

**`main` con solo el `spec.md` no es «mergeada».** Significa que la spec entró y la
implementación se quedó en una rama o en el árbol de trabajo. Tampoco vale que la
rama exista, que el PR esté aprobado o que el estado local diga `implementada`:
`unauthorized`/`unmerged` trabajo no se archiva. Si el trabajo está sin commitear,
para y dilo con el `git status` a la vista.

## 2. Identificar la iniciativa

Por orden de fiabilidad:

1. La rama del PR: `iniciativa/NNN-slug`.
2. El título del PR: `… (NNN)`.
3. Los ficheros tocados: `docs/iniciativas/NNN-slug/**`.

Con dos candidatas o ninguna, **pregunta**. Un número mal archivado no se deshace
sin ruido en la historia.

## 3. Puerta de cierre (todo o nada)

Si algo falla, se informa de qué falta y no se mueve ni un fichero.

| Comprobación | Cómo se verifica |
|---|---|
| No queda trabajo abierto, **incluidas las tareas humanas** | `rg -n '^\s*- \[ \]' docs/iniciativas/NNN-slug/todo.md` sin resultados |
| La spec dice que terminó | `rg -n '^> \*\*Estado:\*\* implementada' docs/iniciativas/NNN-slug/spec.md` |
| Los documentos vivos describen el resultado | `docs/arquitectura.md`, `docs/operacion.md`, `docs/desarrollo.md`, `CONTEXT.md` leídos, no supuestos |
| Los enlaces resuelven | `make docs-check` en verde |
| El CI pasó | `gh pr checks <n>` en la PR mergeada, o `make ci` en local |
| El índice cuenta la verdad | la fila de `docs/iniciativas/README.md` coincide con lo que hay |

Una tarea humana pendiente (`P7`, rotación de un secreto, un smoke) **bloquea** el
archivo: la iniciativa sigue activa aunque el código esté terminado.

## 4. Mover

```bash
git mv docs/iniciativas/NNN-slug docs/iniciativas/archivo/NNN-slug
```

Siempre `git mv`: conserva la historia como renombrado. Nunca copiar y borrar, ni
crear la carpeta a mano.

## 5. Reparar enlaces: lo que más se rompe

La carpeta baja un nivel, así que **todo enlace relativo que salga de ella gana un
`../`**. Enlaces internos (`spec.md`, `plan.md`, `todo.md` entre sí) no cambian.

| Antes (en `docs/iniciativas/NNN-slug/`) | Después (en `docs/iniciativas/archivo/NNN-slug/`) |
|---|---|
| `../../adr/0033-x.md` | `../../../adr/0033-x.md` |
| `../035-x/spec.md` → 035 **sigue activa** | `../../035-x/spec.md` |
| `../029-x/spec.md` → 029 **ya archivada** | `../029-x/spec.md` (hermana en `archivo/`) |
| `../../CONTEXT.md` | `../../../CONTEXT.md` |

Al revés, **quien apunta a la iniciativa desde fuera** gana `archivo/`:

- `docs/iniciativas/README.md`, `docs/arquitectura.md`, ADRs, `docs/edu/**`, reglas.
- Enlaces cruzados de otras iniciativas activas: `iniciativas/033-x/spec.md` →
  `iniciativas/archivo/033-x/spec.md`.

Recuento rápido de lo que hay que reescribir:

```bash
# enlaces hacia arriba dentro de la iniciativa movida
rg -n -o '\]\(\.\./[^)]+\)' docs/iniciativas/archivo/NNN-slug | sort -u
# referencias desde el resto del repo
rg -n 'NNN-slug' --glob '*.md' docs CONTEXT.md README.md .agents
```

No se inventa el destino: se comprueba que existe. `make docs-check` (paso 7) es la
red de seguridad y enumera cada enlace roto.

## 6. Cerrar la documentación

- `spec.md`: la cabecera con la fecha de hoy y, si no estaba, `> **Implementada:**
  YYYY-MM-DD` con una línea de dónde vive cada pieza.
- `todo.md` y `plan.md`: fecha de cabecera.
- `docs/iniciativas/README.md`: **quitar la fila** de «Activas» y actualizar su
  cabecera. Las archivadas no se listan (así están 001–032); la historia queda en
  `archivo/` y en git.
- `docs/arquitectura.md` §6 y `docs/iniciativas/README.md` si nombraban el estado de
  la iniciativa o de su fase.
- Prohibido dejar un documento marcado «obsoleto», una carpeta `old/` o una copia
  «final»: o se corrige, o se borra con `git rm`.

## 7. Verificar

```bash
make docs-check
```

Debe salir `docs-check: OK`. Si el commit de archivo tocara código (no debería),
`make ci`. Comprueba también que el índice no menciona la iniciativa en «Activas» y
que ningún documento vivo dice «pendiente» de algo ya implementado.

## 8. Commit

Conventional Commits, en español, un solo commit de documentación:

```
docs(iniciativas): archivar la NNN <título corto>

Mueve docs/iniciativas/NNN-slug a archivo/: la PR #<n> está mergeada, la spec
queda implementada y no le quedan tareas abiertas.
```

Sin atribución de agente: nada de «Made by Cursor» ni `Co-authored-by` de la IA.

## 9. Informe

Devuelve, en cifras: número y título; la prueba de que está en `main` (commit);
cuántos enlaces se reescribieron y dónde; qué fila salió del índice; qué documentos
vivos se tocaron; y qué **no** se hizo y por qué (una tarea humana abierta, un enlace
que apuntaba a algo inexistente, una duda).

## Reglas duras

- **No se archiva nada que no esté en `main`.** Ni con la rama mergeada en local.
- **Un número no se reutiliza**, tampoco el de una iniciativa archivada.
- **No se archiva una spec en `borrador`** ni una con tareas `[ ]`.
- **No se borra historia:** lo que sobra dentro de la iniciativa (notas superadas,
  auditorías) se borra con `git rm`, no se archiva duplicado.
- **No se edita `image/claude/skills/**`**: es la copia que vuelca la imagen.
- Ante la duda de si la iniciativa está cerrada, se pregunta antes de mover.

## Errores frecuentes

| Síntoma de `docs-check` | Causa |
|---|---|
| `enlace roto -> ../../adr/…` | falta el `../` extra del paso 5 |
| `enlace roto -> ../035-x/spec.md` | el destino sigue activo: necesita `../../` |
| `no aparece en docs/iniciativas/README.md` | se quitó la fila del índice antes de mover la carpeta |
| `la primera linea debe ser 'Última modificación: …'` | la cabecera del índice se tocó sin respetar el formato |
| `numero NNN repetido con …` | se creó una carpeta nueva en `archivo/` en vez de moverla |
