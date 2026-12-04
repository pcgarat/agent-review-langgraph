# Ant Design v6 · componentes para workspaces

AntD 6.7.x. Todo lo de aquí asume React >= 18 y `@ant-design/icons@6`.
Si el proyecto usa v5, **no apliques esta guía a ciegas**: primero actualiza
o consulta las props de v5.

Índice: [Setup](#setup-mínimo) · [Layout](#layout-y-contenedores) ·
[Tablas](#tabla-de-datos) · [Formularios](#formularios) ·
[Overlays](#overlays-modales-drawers-mensajes) · [Navegación](#navegación) ·
[Feedback](#feedback) · [Iconos](#iconos) · [Deprecaciones v5→v6](#deprecaciones-v5--v6)

## Setup mínimo

```tsx
import { App, ConfigProvider, theme } from 'antd';
import esES from 'antd/locale/es_ES';

<ConfigProvider
  locale={esES}
  theme={{ algorithm: theme.defaultAlgorithm, token: { borderRadius: 6 } }}
>
  <App>{/* children: aquí sí puedes usar App.useApp() */}</App>
</ConfigProvider>
```

`<App>` no es decorativo: proporciona `message`, `notification` y `modal`
con el **contexto de tema y de React** (`App.useApp()`), además de estilos
base. Sin él, `message.success()` estático funciona pero ignora el
`ConfigProvider` (colores y locale incorrectos) y no puedes usar `await
modal.confirm()`.

```tsx
const { message, notification, modal } = App.useApp();
```

## Layout y contenedores

| Componente | Uso en un workspace |
|---|---|
| `Flex` | Sustituye `div` con `display:flex`. Props: `vertical`, `gap` (`'small' \| 'medium' \| 'large' \| number`), `justify`, `align`, `wrap`, `flex`, `component` |
| `Space` | Separación entre controles. `orientation` (antes `direction`), `size`, `wrap`, `separator` (antes `split`) |
| `Space.Compact` | Agrupar botones/inputs pegados (reemplaza `Button.Group`, `Input.Group`, `Dropdown.Button`) |
| `Layout` + `Header/Sider/Content/Footer` | Estructura de página *fuera* del dock (barra superior de la app, no del workspace) |
| `Splitter` | Dividir **dentro** de un panel: `orientation` (`horizontal`/`vertical`), `Splitter.Panel` con `defaultSize`, `min`, `max`, `collapsible`, `resizable`, `size`; callbacks `onResize`, `onResizeStart`, `onResizeEnd` |
| `Card` | Agrupar contenido de un panel con cabecera: `variant` (`outlined`/`borderless`), `styles.header`, `styles.body`, `extra`, `size` |
| `Divider` | Separar secciones: `orientation` (antes `type`), `titlePlacement` |
| `Typography` | `Title`, `Text` (`type="secondary"`), `Paragraph`, `Link`; `copyable`, `ellipsis` (muy útil en tabs y celdas) |

Notas de layout: `Sider` tiene `collapsible`/`breakpoint`; para el armazón del
workspace, el equivalente real es un edge group de Dockview, no un `Sider`.

### Scroll dentro de un panel

```tsx
<Flex vertical style={{ height: '100%', minHeight: 0 }}>
  <Flex style={{ padding: 12, borderBottom: '1px solid var(--ant-color-border-secondary)' }}>
    {/* toolbar fija */}
  </Flex>
  <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: 12 }}>
    {/* contenido scrolleable */}
  </div>
</Flex>
```

`minHeight: 0` en cada nivel flex es lo que evita el clásico "el panel crece
infinitamente y la toolbar desaparece".

## Tabla de datos

```tsx
<Table<Row>
  rowKey="id"
  size="small"                      // small | medium | large
  columns={columns}
  dataSource={rows}
  loading={isLoading}
  pagination={false}                // en paneles pequeños, paginación manual o virtual
  virtual                           // filas virtualizadas (necesita scroll.y numérico)
  scroll={{ y: 480, x: 'max-content' }}
  rowSelection={{ type: 'checkbox', selectedRowKeys, onChange }}
  onRow={(row) => ({ onClick: () => open(row), style: { cursor: 'pointer' } })}
/>
```

- `columns[].render(value, record, index)` para celdas, `sorter`, `filters` +
  `onFilter`, `fixed`, `ellipsis`, `align`, `width`.
- `Table` no pagina en virtual mode de forma automática: combínalo con
  `pagination={false}` y scroll propio.
- Deprecaciones relacionadas: `pagination.position` → `pagination.placement`;
  los callbacks `onSelectAll`/`onSelectInvert`/`onSelectNone`/`onSelectMultiple`
  → `onChange`; `filterDropdownOpen` → `filterDropdownProps.open`.
- Filas vacías: `locale={{ emptyText: <Empty ... /> }}`.

`Tree`, `TreeSelect`, `Descriptions` (usa `items`, no children),
`Statistic` (`styles.content` en vez de `valueStyle`), `Segmented` para
conmutadores compactos, `Card`/`List` para listados simples.

## Formularios

```tsx
const [form] = Form.useForm<Values>();

<Form form={form} layout="vertical" onFinish={save}
      initialValues={defaults} requiredMark="optional">
  <Form.Item name="name" label="Nombre"
             rules={[{ required: true, message: 'Obligatorio' }]}>
    <Input allowClear />
  </Form.Item>
  <Form.Item name="mode" label="Modo">
    <Select options={MODES} />
  </Form.Item>
</Form>
```

- `layout`: `horizontal | vertical | inline`. En paneles estrechos, `vertical`.
- `Form.Item` con `dependencies`/`shouldUpdate` para campos condicionales;
  evita re-render de todo el formulario con `shouldUpdate={(a, b) => ...}`.
- `Form.useWatch('field', form)` para reaccionar a un campo sin re-render global.
- Validación asíncrona: `rules: [{ validator: async () => ... }]`. Al cerrar el
  panel, cancela peticiones pendientes.
- Guarda el `form` por panel; no compartas una instancia entre paneles.
- `Input.Number`: usa `variant` en vez de `bordered`; `addonBefore`/`addonAfter`
  sustituidos por `Space.Compact`.
- `Input`, `Select`, `DatePicker`: `variant` sustituye a `bordered`;
  `popupClassName` → `classNames.popup.root`; `dropdownRender` → `popupRender`;
  `onDropdownVisibleChange` → `onOpenChange`.
- `Upload` + `Dragger` para drag & drop de ficheros **dentro** de un panel: no
  compite con el drag de pestañas de Dockview porque está en el contenido.

## Overlays: modales, drawers, mensajes

```tsx
const [modal, contextHolder] = Modal.useModal();   // si necesitas await
const ok = await modal.confirm({ title: '¿Cerrar sin guardar?', okText: 'Cerrar' });

<Drawer open={open} onClose={close} size="large"    // width -> size
        title="Inspector" destroyOnHidden />       // destroyOnClose -> destroyOnHidden
```

| Componente | Props clave v6 |
|---|---|
| `Modal` | `open` (no `visible`), `styles.body`/`styles.mask`, `mask.closable`, `focusable.focusTriggerAfterClose`, `destroyOnHidden`, `footer={(_, { OkBtn, CancelBtn }) => ...}` |
| `Drawer` | `open`, `size` (no `width`/`height`), `styles.section` (antes `styles.content`), `mask.closable`, `destroyOnHidden` |
| `Popover` / `Tooltip` | `styles.root`, `styles.container`, `classNames.root`, `destroyOnHidden`; `placement` sin sufijo `Center` |
| `Dropdown` | `popupRender`, `classNames.root`, `styles.root`, `onOpenChange`; `Dropdown.Button` → `Space.Compact + Dropdown + Button` |
| `message` / `notification` | Usa `App.useApp()`; `title` sustituye a `message`; `actions` sustituye a `btn` |
| `Tour` | Onboarding del workspace (muy útil la primera vez) |

En un workspace, prefiere **paneles o drawers** a modales: un modal bloquea el
resto del dock y rompe el flujo multitarea. Reserva `Modal` para
confirmaciones destructivas breves.

`mask.blur` está desactivado por defecto desde 6.3; actívalo en
`ConfigProvider` (`modal.mask.blur`, `drawer.mask.blur`) si lo quieres.

## Navegación

- `Menu`: `items` (no children), `mode="inline"`, `selectedKeys`,
  `onClick`. Útil en un panel de navegación o en un edge group.
- `Breadcrumb`: `items`, `separator`.
- `Tabs`: para **subsecciones dentro de un panel**. `items`, `tabPlacement`
  (antes `tabPosition`), `destroyOnHidden` (antes `destroyInactiveTabPane`),
  `indicator={{ size }}`, `type="card" | "editable-card"`. `Tabs.TabPane`
  eliminado → `items`.
- `Anchor`: `items`; para documentación larga dentro de un panel.
- `Steps`: `items` con `content`/`title`; `orientation`, `type="dot"`
  (antes `progressDot`).
- `Segmented` para alternar vistas (tabla/árbol/código).
- `Command palette`: no hay componente; hazla con `Modal` + `Input` + `List`
  (patrón en `patrones-workspace.md`).

Regla anti-confusión: **`Tabs` de antd nunca representa ventanas del
workspace**. Si el usuario espera arrastrar, cerrar, dividir o flotar, eso es
un panel de Dockview.

## Feedback

| Necesidad | Componente |
|---|---|
| Carga de un panel | `Skeleton` (mejor que `Spin` para contenido estructurado) o `Spin` (`tip` → `description` desde 6.3) |
| Resultado vacío | `Empty` con acción (`styles.image` en vez de `imageStyle`) |
| Error de panel | `Result status="error"` + botón "Reintentar" |
| Estado global de la app | `Alert` (`title` en vez de `message`, `closable.onClose`) |
| Progreso | `Progress` (`size` en vez de `width`/`strokeWidth`, `railColor` en vez de `trailColor`) |
| Etiquetas de estado | `Tag` (`variant="filled"` en vez de `bordered={false}`, `variant="solid"` en vez de `color="x-inverse"`) |
| Badges en tabs | `Badge` en el `tabComponent` |

Ojo: `Tag` ya no añade margen final; si dependías de él, añádelo con
`ConfigProvider` `tag.styles` o `Flex gap`.

## Iconos

`@ant-design/icons@6`, emparejado con antd 6.

```tsx
import { CloseOutlined, ReloadOutlined, SettingOutlined } from '@ant-design/icons';
<Button type="text" size="small" icon={<ReloadOutlined />} aria-label="Recargar" />
```

- En tabs de Dockview, el icono suele ir en `tabComponents`, no en el botón.
- `aria-label` obligatorio cuando el botón solo tiene icono.

## Deprecaciones v5 → v6

Warnings en consola y eliminación en v7. Tabla resumida de lo que aparece en
una UI de workspace:

| v5 | v6 |
|---|---|
| `visible` / `onVisibleChange` | `open` / `onOpenChange` |
| `destroyOnClose`, `destroyInactiveTabPane`, `destroyInactivePanel`, `destroyPopupOnHide`, `destroyTooltipOnHide` | `destroyOnHidden` |
| `bordered` (Input, Select, Table, Card, DatePicker, Cascader…) | `variant` |
| `bodyStyle` / `headStyle` / `headerStyle` / `footerStyle` / `wrapperStyle` / `contentStyle` / `maskStyle` | `styles.body` / `styles.header` / `styles.footer` / `styles.root` / `styles.content` / `styles.mask` |
| `dropdownClassName` / `popupClassName` / `overlayClassName` / `dropdownStyle` / `overlayStyle` | `classNames.popup.root` / `classNames.root` / `styles.popup.root` / `styles.root` |
| `dropdownRender` | `popupRender` |
| `onDropdownVisibleChange` / `onPopupVisibleChange` | `onOpenChange` |
| `dropdownMatchSelectWidth` | `popupMatchSelectWidth` |
| `size="middle"` / `size="default"` | `size="medium"` (según componente) |
| `tabPosition` | `tabPlacement` |
| `Tabs.TabPane`, `Timeline.Item`, `Breadcrumb.Item`, `Descriptions` children, `Menu` children, `Collapse` children | `items` |
| `Button.Group`, `Input.Group`, `Dropdown.Button` | `Space.Compact` |
| `Space direction` / `Space split` | `orientation` / `separator` |
| `Splitter layout` | `orientation` |
| `Divider type` | `orientation` |
| `Timeline mode="left" \| "right"` | `mode="start" \| "end"` |
| `Statistic valueStyle` | `styles.content` |
| `Progress width` / `strokeWidth` / `trailColor` / `gapPosition` | `size` / `railColor` / `gapPlacement` |
| `Alert message` (título) / `closeText` / `closeIcon` / `onClose` | `title` / `closable.closeIcon` / `closable.onClose` |
| `Notification btn` / `message` | `actions` / `title` |
| `Tag bordered={false}` / `color="x-inverse"` | `variant="filled"` / `variant="solid"` |
| `Card tab` | `label` |
| `Spin tip` | `description` |
| `Steps labelPlacement` / `progressDot` / `direction` / `items.description` | `titlePlacement` / `type="dot"` / `orientation` / `items.content` |
| `Table pagination.position` | `pagination.placement` |
| `Avatar.Group maxCount` / `maxStyle` / `maxPopoverPlacement` / `maxPopoverTrigger` | `max={{ count }}` / `max={{ style }}` / `max={{ popover }}` |
| `FloatButton description` | `content` |
| `Image wrapperStyle` | `styles.root` |
| `Modal maskClosable` / `Drawer maskClosable` | `mask.closable` |
| `Collapse expandIconPosition` | `expandIconPlacement` |
| `Carousel dotPosition` | `dotPlacement` |

`size` unificado a `'large' | 'medium' | 'small'` (6.3.x). Use `Scripts` en CI
(`scripts/check_antd_v6.py`) para no reintroducir estas props.

## Comunes a todos los componentes

- `className`, `style`, `rootClassName`, `classNames`, `styles` (semantic DOM:
  `classNames.root`, `classNames.body`, …) y, en v6, `SemanticDOM` documentado
  por componente.
- `ConfigProvider` puede fijar cualquier prop por componente:
  `<ConfigProvider button={{ size: 'small' }}>`.
- Evita `!important` y selectores sobre clases internas (`.ant-table-cell`):
  v6 cambió el DOM de varios componentes. Usa `classNames`/`styles` semánticos
  o tokens de componente.
