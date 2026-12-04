# Testing de un workspace Dockview + AntD

Dos capas distintas y con herramientas distintas:

| Capa | Herramienta | Qué prueba |
|---|---|---|
| Lógica de paneles, registro, persistencia, hooks | Vitest + Testing Library (jsdom) | Que el contrato funciona sin depender de la geometría real |
| Layout real, drag & drop, tema, popouts | Playwright (Chromium real) | Que el usuario puede mover, cerrar y ver bien los paneles |

Regla: jsdom **no** implementa layout. Un `DockviewReact` en jsdom mide
`0×0`, así que no esperes posiciones reales. Prueba ahí las funciones puras y
los componentes de panel; el dock completo, en Playwright.

## Setup de Vitest (jsdom)

Paquetes: `vitest`, `@testing-library/react`, `@testing-library/user-event`,
`@testing-library/jest-dom`, `jsdom`.

```ts
// vitest.setup.ts
import '@testing-library/jest-dom/vitest';
import { vi } from 'vitest';

class ResizeObserverMock {
  observe() {} unobserve() {} disconnect() {}
}
vi.stubGlobal('ResizeObserver', ResizeObserverMock);

Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: (query: string) => ({
    matches: false, media: query, onchange: null,
    addListener: vi.fn(), removeListener: vi.fn(),
    addEventListener: vi.fn(), removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }),
});

// antd usa getComputedStyle y a veces getBoundingClientRect en overlays
vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
  x: 0, y: 0, width: 800, height: 600, top: 0, left: 0, right: 800, bottom: 600,
  toJSON: () => ({}),
} as DOMRect);
```

Sin `ResizeObserver` y `matchMedia`, antd (Modal, Table, Grid) y Dockview
lanzan errores al montar. Es la causa nº1 de "mis tests revientan al añadir antd".

## Qué testear en Vitest

### 1. Registro de paneles y helpers puros

```ts
import { describe, expect, it, vi } from 'vitest';
import { openOrActivate } from '../src/workspace/commands';

describe('openOrActivate', () => {
  it('activa el panel existente en vez de duplicarlo', () => {
    const existing = { api: { isActive: false, setActive: vi.fn() } };
    const api = {
      getPanel: vi.fn().mockReturnValue(existing),
      addPanel: vi.fn(),
    } as any;

    openOrActivate(api, { id: 'console', component: 'console' });

    expect(api.addPanel).not.toHaveBeenCalled();
    expect(existing.api.setActive).toHaveBeenCalledOnce();
  });
});
```

Este es el test que evita el bug de StrictMode y el de ids duplicados.

### 2. Persistencia y migración de layout

```ts
it('cae al layout por defecto si la versión no coincide', () => {
  const applyDefault = vi.fn();
  const api = { fromJSON: vi.fn() } as any;
  const raw = JSON.stringify({ schemaVersion: 999, dockview: {} });

  restoreLayout(api, raw, applyDefault);

  expect(api.fromJSON).not.toHaveBeenCalled();
  expect(applyDefault).toHaveBeenCalledWith(api);
});

it('no revienta con JSON corrupto', () => {
  const applyDefault = vi.fn();
  restoreLayout({ fromJSON: vi.fn() } as any, '{no-json', applyDefault);
  expect(applyDefault).toHaveBeenCalled();
});
```

### 3. Componentes de panel (sin dock)

Renderiza el panel directamente pasando un `api` falso:

```tsx
const fakeApi = {
  id: 'editor:doc-1', title: 'doc-1', isActive: true,
  setTitle: vi.fn(), close: vi.fn(),
  onDidVisibilityChange: () => ({ dispose: vi.fn() }),
  updateParameters: vi.fn(),
} as unknown as DockviewPanelApi;

render(
  <ConfigProvider theme={{ algorithm: theme.defaultAlgorithm }}>
    <EditorPanel api={fakeApi} containerApi={{} as any} params={{ fileId: 'doc-1' }} />
  </ConfigProvider>,
);
```

Envuelve siempre en `ConfigProvider` (y en `App` si el panel usa
`App.useApp()`), o los tests verán colores/contexto por defecto.

### 4. Tema

```tsx
it('el dock hereda el fondo del token de antd', () => {
  render(<WorkspaceShell dark={false} onToggleTheme={() => {}} />);
  const dock = document.querySelector('.dockview-theme-light');
  expect(dock).not.toBeNull();
  const bg = getComputedStyle(dock as HTMLElement).getPropertyValue('--dv-group-view-background-color').trim();
  expect(bg).toBe('var(--ant-color-bg-container)');
});
```

Comprueba el valor computado en el elemento del dock, no un `style` inline del
padre: Dockview declara `--dv-*` en su propio nodo y una variable heredada no
llega a verse. No compares hex (cambian entre versiones de antd).

### 5. Hooks con eventos

Los eventos de Dockview devuelven `{ dispose }`. Testea que se liberan:

```ts
it('libera las suscripciones al desmontar', () => {
  const dispose = vi.fn();
  const api = { onDidActivePanelChange: () => ({ dispose }) } as any;
  const { unmount } = renderHook(() => useActivePanelSync(api));
  unmount();
  expect(dispose).toHaveBeenCalled();
});
```

## Playwright: el dock de verdad

jsdom no sirve para medir ni arrastrar. Chromium sí.

```ts
// e2e/workspace.spec.ts
import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.clear());
  await page.goto('/');
});

test('restaura el layout tras recargar', async ({ page }) => {
  await expect(page.getByRole('tab', { name: 'Editor' })).toBeVisible();

  const box = await page.getByRole('tab', { name: 'Editor' }).boundingBox();
  await page.mouse.move(box!.x + 20, box!.y + 10);
  await page.mouse.down();
  await page.mouse.move(box!.x + 400, box!.y + 10, { steps: 12 });
  await page.mouse.up();

  await page.reload();
  await expect(page.getByRole('tab', { name: 'Editor' })).toBeVisible();
});
```

Notas prácticas de DnD en Playwright:

- Mueve con `steps` (10–20): un salto único no dispara las transiciones que
  Dockview espera y el drop no ocurre.
- Haz el drag sobre la **tab**, no sobre el contenido: el contenido suele
  tener handlers propios.
- Para flotantes/popout, usa `page.waitForEvent('popup')` y valida la nueva
  página; recuerda que el tema no se hereda allí.
- Comprueba el estado con `localStorage.getItem('workspace.layout')` en vez de
  comparar píxeles.

### Snapshots visuales del tema

```ts
test('tema oscuro', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/');
  await expect(page).toHaveScreenshot('workspace-dark.png', { maxDiffPixelRatio: 0.02 });
});
```

Estabiliza el snapshot: desactiva animaciones
(`page.emulateMedia({ reducedMotion: 'reduce' })`), espera fuentes
(`document.fonts.ready`) y fija el viewport. Un snapshot con `Math.random()` en
los ids es un test roto esperando a fallar.

### Accesibilidad y teclado

```ts
test('se puede navegar por tabs con teclado', async ({ page }) => {
  await page.getByRole('tab', { name: 'Editor' }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'Consola' })).toBeFocused();
});
```

Complementa con `@axe-core/playwright` en la home del workspace.

## Checklist de testing

- [ ] Mocks de `ResizeObserver` y `matchMedia` en el setup.
- [ ] `openOrActivate` probado (no duplica, sí activa).
- [ ] Restauración con JSON corrupto y versión antigua → fallback.
- [ ] Suscripciones liberadas al desmontar.
- [ ] Un test de panel con `ConfigProvider` + `App`.
- [ ] Un e2e de drag & drop real y uno de recarga con layout persistido.
- [ ] Snapshot visual claro y oscuro con animaciones desactivadas.
- [ ] Sin `waitForTimeout` arbitrarios: usa `expect(...).toBeVisible()`.
