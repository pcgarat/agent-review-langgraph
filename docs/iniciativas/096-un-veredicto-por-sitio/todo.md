Última modificación: 2026-12-31 | Creado: 2026-12-31

# Tareas — Un sitio del código, un veredicto (096)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que cierra
> cada tarea, con los documentos vivos que toque.

## Bloque A — el tope y el confirmado mal escrito

- [x] **VS1** `_verification_candidates` cuenta sitios. Tests: cuatro personas en un sitio
      gastan uno, y el sitio entra por su candidato más grave (D1, D2).
- [x] **VS2** `confirmed_without_scenario` y `published_when_held`: con `hold`, se publica
      degradado. Tests del motor y del grafo, también con cita no servida (D7).
- [x] **VS3** Medir con el barrido y documentar: ADR-0089, documentos vivos, ayuda y
      catálogo del escritorio.

**Checkpoint A.** 24 de 24 defectos en el barrido y `token-en-bitacora` publicado.

## Bloque B — un veredicto por defecto

- [ ] **VS4** Traer la rama de los modelos baratos (`0034`) y resolver las versiones de los
      tests de migraciones.
- [ ] **VS5** Contrato del verificador: entra el grupo, sale un veredicto por defecto con
      sus ids (D3). Tests: ids que faltan, repetidos o desconocidos (D6).
- [ ] **VS6** `verify` llama una vez por sitio, adjudica cada defecto y funde en `merged`
      los hallazgos del mismo (D5). Tests: un sitio con dos defectos reales, un tema
      protegido, un *grounded* y un reintento.
- [ ] **VS7** Barrido y examen con el contrato nuevo.
- [ ] **VS8** ADR que matiza el 0014, documentos vivos, ayuda y `verifier.md`.

**Checkpoint B.** Un hallazgo por defecto en `m-pedido` y ningún defecto perdido.

## Bloque C — cierre

- [ ] **VS9** Regrabar los siete casos en `grafo` y `completa`. Gasta modelo: lo confirma
      una persona.
- [ ] **VS10** Medir, `make ci` en verde y cerrar la spec.
