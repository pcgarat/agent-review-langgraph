#!/usr/bin/env node
/**
 * Añade un panel al scaffold (o a un proyecto que copie su estructura).
 *
 *   node scripts/scaffold.mjs inspector
 *   node scripts/scaffold.mjs inspector --title=Inspector --dir=/ruta/al/proyecto
 *
 * Crea src/panels/<Name>Panel.tsx y registra el tipo, el componente y una
 * entrada en el layout por defecto. No toca el tema ni el shell.
 * No escribe nada si no puede actualizar los tres ficheros.
 */
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';

const args = process.argv.slice(2).filter((arg) => arg !== '--');
const nameArg = args.find((arg) => !arg.startsWith('--'));
const dirFlag = args.find((arg) => arg.startsWith('--dir='));
const titleFlag = args.find((arg) => arg.startsWith('--title='));

if (!nameArg) {
  console.error('Uso: node scripts/scaffold.mjs <nombre> [--title=Título] [--dir=/ruta]');
  process.exit(1);
}

const slug = nameArg
  .replace(/panel$/i, '')
  .replace(/[^a-zA-Z0-9]+/g, '-')
  .replace(/^-|-$/g, '')
  .toLowerCase();
if (!/^[a-z][a-z0-9-]*$/.test(slug)) {
  console.error(`Nombre inválido: ${nameArg}`);
  process.exit(1);
}

const pascal = slug
  .split('-')
  .map((part) => part[0].toUpperCase() + part.slice(1))
  .join('');
const title = titleFlag ? titleFlag.slice('--title='.length) : pascal;
const root = resolve(dirFlag ? dirFlag.slice('--dir='.length) : process.cwd());

const panelFile = join(root, 'src/panels', `${pascal}Panel.tsx`);
const typesFile = join(root, 'src/workspace/types.ts');
const registryFile = join(root, 'src/workspace/panelRegistry.ts');
const layoutFile = join(root, 'src/workspace/layout.ts');

for (const file of [typesFile, registryFile, layoutFile]) {
  if (!existsSync(file)) {
    console.error(`No encuentro ${file}. Ejecuta el script en la raíz del scaffold.`);
    process.exit(1);
  }
}
if (existsSync(panelFile)) {
  console.error(`Ya existe ${panelFile}`);
  process.exit(1);
}

const typeName = `${pascal}Params`;
const componentKey = slug.replace(/-/g, '');

function fail(message) {
  console.error(message);
  process.exit(1);
}

let types = readFileSync(typesFile, 'utf8');
if (types.includes(`export type ${typeName}`)) fail(`${typeName} ya existe`);
types += `\nexport type ${typeName} = {\n  id: string;\n};\n`;

let registry = readFileSync(registryFile, 'utf8');
if (new RegExp(`\\b${componentKey}:`).test(registry)) fail(`La clave '${componentKey}' ya está en el registro`);

const panelImportAt = registry.lastIndexOf("from '../panels/");
if (panelImportAt < 0) fail('panelRegistry.ts no importa desde ../panels');
const importLineEnd = registry.indexOf('\n', panelImportAt);
registry =
  registry.slice(0, importLineEnd + 1) +
  `import { ${pascal}Panel } from '../panels/${pascal}Panel';\n` +
  registry.slice(importLineEnd + 1);

const typeImport = registry.match(/import type \{([^}]+)\} from '\.\/types';/);
if (!typeImport) fail('panelRegistry.ts no importa tipos desde ./types');
registry = registry.replace(
  typeImport[0],
  `import type {${typeImport[1].trimEnd()}, ${typeName} } from './types';`,
);

const registryClose = '\n} satisfies Record';
if (!registry.includes(registryClose)) fail('panelRegistry.ts no cierra panelComponents con satisfies');
registry = registry.replace(
  registryClose,
  `\n  ${componentKey}: ${pascal}Panel as FC<IDockviewPanelProps<${typeName}>>,${registryClose}`,
);

let layout = readFileSync(layoutFile, 'utf8');
const layoutTypeImport = layout.match(/import type \{([^}]+)\} from '\.\/types';/);
if (!layoutTypeImport) fail('layout.ts no importa tipos desde ./types');
layout = layout.replace(
  layoutTypeImport[0],
  `import type {${layoutTypeImport[1].trimEnd()}, ${typeName} } from './types';`,
);

const panelsStart = layout.indexOf('export const defaultPanels');
const panelsEnd = layout.indexOf('\n];', panelsStart);
if (panelsStart < 0 || panelsEnd < 0) fail('layout.ts no tiene el array defaultPanels');
const safeTitle = title.replace(/\\/g, '\\\\').replace(/'/g, "\\'");
const entry = `  {
    id: '${componentKey}:main',
    component: '${componentKey}',
    title: '${safeTitle}',
    params: { id: '${componentKey}:main' } satisfies ${typeName},
    position: { direction: 'within' },
  },`;
layout = `${layout.slice(0, panelsEnd)}\n${entry}${layout.slice(panelsEnd)}`;

writeFileSync(
  panelFile,
  `import { Typography } from 'antd';
import type { IDockviewPanelProps } from 'dockview-react';
import type { ${typeName} } from '../workspace/types';

export function ${pascal}Panel({ api, params }: IDockviewPanelProps<${typeName}>) {
  return (
    <div className="panel-body">
      <Typography.Title level={5} style={{ marginTop: 0 }}>
        {api.title}
      </Typography.Title>
      <Typography.Text type="secondary">
        Panel <Typography.Text code>{params.id}</Typography.Text>
      </Typography.Text>
    </div>
  );
}
`,
);
writeFileSync(typesFile, types);
writeFileSync(registryFile, registry);
writeFileSync(layoutFile, layout);

console.log(`Panel ${pascal}Panel registrado como '${componentKey}'.`);
console.log('Siguiente paso: npm run typecheck');
