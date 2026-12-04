# Scaffold Vite + React + Dockview + Ant Design

App mínima que ya cumple el contrato de la skill `web-ui-dockview-antd`:

- Dockview 8 como armazón (tabs, grupos, menú contextual, persistencia).
- Ant Design 6 para los controles y el tema claro/oscuro.
- Las variables `--dv-*` salen de los tokens `--ant-*` (ver `src/layout/dockview-theme.css`).
- Layout versionado en `localStorage` (`workspace.layout`).

```bash
cp -a assets/scaffold-vite mi-app
cd mi-app
npm install
npm run dev
```

`npm run typecheck` y `npm run build` tienen que pasar antes de dar el scaffold por adaptado.

Un panel nuevo, desde la raíz del proyecto copiado:

```bash
node /ruta/a/la/skill/scripts/scaffold.mjs inspector --title=Inspector
```
