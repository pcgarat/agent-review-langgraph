Última modificación: 2026-12-31 | Creado: 2026-12-31

# Tareas — El verificador dice si es verdad y si merece un comentario (097)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que cierra
> cada tarea, con los documentos vivos que toque.

## Bloque A — código

- [x] **VP1** `impact` en el contrato del verificador, con una petición de corrección (D1, D2, D5).
- [x] **VP2** `gate:impact` en la política, sin tocar `P0` ni temas protegidos (D3, D4, D6).
- [x] **VP3** Completar las citas sin línea (D7, D8).
- [x] **VP4** Migración `0037`, ADR-0091, `verifier.md`, documentos vivos y ayuda del nodo.
- [x] **VP5** Probar en el PR 107 con `glm5.3-flash`.

**Checkpoint A.** Tests en verde y el defecto real del PR 107 publicado.

## Bloque C — el cambio entero (enmienda, va antes de VP6)

- [x] **VP7** Un fichero que el PR cambia se lee con su diff, y la frase de la causa en otro
      fichero, con la migración `0039` (D10, D11).
- [x] **VP8** Completar la ruta abreviada y devolver una vez la cita que no prueba (D12, D13).
- [x] **VP9** Publicar un escalón abajo lo grave que quedó sin decidir (D14).
- [x] **VP10** ADR-0093, `verifier.md` y documentos vivos.
- [x] **VP11** Regrabar las catorce y comprobar el «hecho cuando» de la enmienda.

**Checkpoint C.** Tests en verde, salvo los que dependen de las grabaciones.

## Bloque B — cierre

- [ ] **VP6** Con las grabaciones de la 096 (VS9), comprobar que ninguno de los 24 defectos
      se queda fuera del PR por su `impact`, y cerrar la spec.
