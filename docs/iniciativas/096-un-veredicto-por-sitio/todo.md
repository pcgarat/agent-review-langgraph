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

- [x] **VS5** Contrato del verificador: entra el grupo, sale un veredicto por defecto con
      sus ids (D3). Tests: ids que faltan, repetidos o desconocidos (D6).
- [x] **VS6** `verify` llama una vez por sitio, adjudica cada defecto y funde en `merged`
      los hallazgos del mismo (D5). Tests: un sitio con dos defectos reales, un tema
      protegido, un *grounded* y un reintento.
- [x] **VS7** Barrido y examen con el contrato nuevo, y la fusión simulada sobre los
      veredictos grabados.
- [x] **VS8** Migración `0036`, ADR-0090, documentos vivos, ayuda y `verifier.md`.

**Checkpoint B.** Tests en verde y ningún defecto perdido en la simulación. Que el modelo
agrupe bien se comprueba en el bloque C.

## Bloque D — el agrupador (enmienda, va antes de VS9)

- [x] **VS11** Adaptador `llm_grouper`: dos pasadas unidas, sin código, que nunca paran la
      review (D10, D11). Tests de la respuesta, los fallos y el presupuesto.
- [x] **VS12** `verify` suma el agrupador a la cercanía una sola vez, con 15 por grupo como
      mucho, y `verify_site` admite varios ficheros (D8, D9, D12).
- [x] **VS13** Dial `llm_model_grouper`, migración `0038`, ADR-0092, banco, barrido y examen,
      documentos vivos y escritorio.

**Checkpoint D.** Tests en verde. Que no se pierda ninguno de los 24 defectos se comprueba en
VS10.

## Bloque E — revisión de la rama

- [x] **VS14** Nada se esconde sin que nadie lo juzgue: sin veredicto se publica degradado, la
      `0035` sube el tope sembrado y lo que el tope deja fuera lleva su motivo y su línea.
- [x] **VS15** Sitios de 15 hallazgos como mucho, un cierre devuelto no se pierde y la fusión
      prefiere la línea añadida.
- [x] **VS16** Lo grave con otro `impact` conserva el escalado, y sin verificador un `P2` no se
      rebaja.
- [x] **VS17** Examen y grabación completa: gasto por llamada, trampas fundidas y pasadas
      fallidas del agrupador.

**Checkpoint E.** El barrido de los siete casos da los mismos encontrados, precisión y coste
con la configuración de fábrica, sin regrabar.

## Bloque C — cierre

- [x] **VS4** Traer la rama de los modelos baratos (`0034`) y resolver las versiones de los
      tests de migraciones.
- [x] **VS9** Regrabar los siete casos en `grafo` y `completa`. Gasta modelo: lo confirma
      una persona.
- [ ] **VS10** Medir, `make ci` en verde y cerrar la spec. Contar cuántos confirmados sin
      escenario completo son reales con el verificador nuevo (D7), y mirar si fundir entre ficheros cambia lo
      que casa con las etiquetas.
