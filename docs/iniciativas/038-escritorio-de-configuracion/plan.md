Última modificación: 2026-12-04 | Creado: 2026-12-04

# Plan: escritorio de configuración

## Overview

Un cliente nuevo en `escritorio/` que publica los diales existentes. El panel
de `frontend/` no se modifica. Los ajustes de arranque no se fingen.

## Decisiones de implementación

- Ant Design para los controles y Dockview para las ventanas. El tema se
  puentea con variables `--ant-*` en un selector más específico que el tema de
  Dockview.
- El catálogo de nombres vive en el cliente porque `GET /api/config` no manda
  sección ni ayuda. El orden de los campos es el de `initial`.
- Vite en `:5174` hace de proxy de `/api`, `/config` y `/healthz` hacia el
  `web` (`PANEL_WEB_URL`, por defecto `http://localhost:8090`).
- Sin React Query y sin el código de `frontend/`. El borrador es estado local.

## Orden y dependencias

1. Catálogo, borrador y contrato de guardado, con tests.
2. Ficha, secciones y panel de control dentro del dock.
3. Sesión, ejemplo sin servidor, tema y disposición.
4. `make escritorio-check` y el job de CI.

Depende de que el contrato de [027](../archivo/027-configuracion-desde-el-panel/spec.md)
siga siendo `GET /api/config` y `POST /config`. No depende de cambiar el
servidor.

## Checkpoints

- **C1.** Un operador publica un dial y el panel antiguo ve la misma revisión.
- **C2.** Un dial nuevo del servidor aparece en Otros y el guardado no responde
  400 por faltar en el formulario.

## Riesgos

El de la spec: dos clientes, un almacén. El compare-and-swap ya está. No se
añade otro.
