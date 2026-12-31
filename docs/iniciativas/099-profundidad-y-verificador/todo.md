Última modificación: 2026-12-31 | Creado: 2026-12-31

# 099 — Tareas

## A. El suelo de la profundidad

- [x] **PV1** `depth_floor` en `gate.py`, con sus tres motivos y tests
- [x] **PV2** El nodo `depth` no llama al modelo si hay suelo, y un cambio de CI no baja a `lite`
- [x] **PV3** ADR del suelo y documentos vivos

Checkpoint: `l-nomina`, `l-inventario` y el PR 137 salen `full` sin llamar al modelo.

## B. El verificador

- [x] **PV4** Medida base: lo que se publica con el verificador de hoy, tres pasadas
- [x] **PV5** El escenario que falta se vuelve a pedir una vez
- [x] **PV6** Un fallo confirmado dice quién da la entrada que lo provoca
- [x] **PV7** Los `P3` también pasan por el verificador
- [x] **PV8** Un defecto cierto mal contado se confirma corregido
- [x] **PV9** `medir_review.py` guarda profundidad, veredictos, motivos y citas
- [x] **PV10** Banco del PR 137: hallazgos marcados y tres pasadas

Checkpoint: cada cambio trae su medida contra la base, y el que no mejora se retira.

## C. Validación y cierre

- [x] **PV11** Casos de validación nuevos, escritos por quien no escribe la guía
- [x] **PV12** Candidata cerrada contra los casos de validación
- [x] **PV13** Regrabar los casos visibles
- [x] **PV14** Documentos vivos, tabla de antes y después, `make ci`
- [ ] **PV15** Decidir el merge y si se publica en la configuración (persona)
