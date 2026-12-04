# web-ui-dockview-antd

Skill para construir interfaces web con [Dockview](https://dockview.dev) como motor de layout y [Ant Design](https://ant.design) v6 como sistema de componentes.

Dockview resuelve paneles, pestañas, grupos, flotantes y popout. Ant Design resuelve botones, formularios, tablas, modales y el tema. La skill fija esa frontera, el puente de tema entre ambos y un scaffold de Vite + React que ya compila.

## Instalar

En el usuario (Cursor, Claude Code y el resto de agentes que detecte el CLI):

```bash
npx skills add pcgarat/web-ui-dockview-antd -g -y
```

Solo en el proyecto actual:

```bash
npx skills add pcgarat/web-ui-dockview-antd -y
```

Agentes concretos:

```bash
npx skills add pcgarat/web-ui-dockview-antd -g -y -a cursor -a claude-code
```

El `SKILL.md` está en la raíz del repositorio, que es una de las rutas que descubre [`npx skills`](https://github.com/vercel-labs/skills).

## Qué incluye

| Ruta | Para qué |
|---|---|
| `SKILL.md` | Cuándo usarla y el flujo de trabajo |
| `references/` | API de Dockview, componentes y tokens de Ant Design 6, arquitectura y tests |
| `assets/scaffold-vite/` | App Vite + React 19 + antd 6 + dockview 8 |
| `scripts/scaffold.mjs` | Añade un panel al scaffold |
| `scripts/check_antd_v6.py` | Avisa de props de Ant Design 5 y de colores fijos |

El scaffold:

```bash
cp -a assets/scaffold-vite mi-app
cd mi-app
npm install
npm run dev
```
