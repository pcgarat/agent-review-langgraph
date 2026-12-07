import { useEffect, useState } from 'react'
import { Alert, Button, Card, Empty, Flex, Input, Skeleton, Tooltip, Typography } from 'antd'
import { FileTextOutlined, SearchOutlined } from '@ant-design/icons'
import type { IDockviewPanelProps } from 'dockview-react'

import { MENUS, sectionSpec, selectedEngine, type VcsProvider } from '@/config/catalog'
import { deploymentItems, selectedProvider } from '@/config/deployment'
import { engineChoices, withCurrent } from '@/config/choices'
import { isPristine } from '@/config/draft'
import { listRows, settingGroups } from '@/config/listing'
import { useWorkspace } from '@/config/workspace'
import { nodeRows, NodesSection } from '@/panels/NodesSection'
import { RegistrySection } from '@/panels/RegistrySection'
import { DeploymentSection } from '@/panels/DeploymentSection'
import { CredentialsSection } from '@/panels/CredentialsSection'
import { ProviderBlock } from '@/panels/ProviderBlock'
import { ServersSection } from '@/panels/ServersSection'
import { StackSection } from '@/panels/StackSection'
import { SettingRow } from '@/panels/SettingRow'
import { useSession } from '@/session/session'
import type { PanelParams } from '@/workspace/registry'
import { openNodeHelp } from '@/workspace/nodeHelp'
import { openStackLog } from '@/workspace/stackLog'

const PROVIDER_ITEMS: ReadonlySet<string> = new Set(['vcs_provider', 'github_token', 'twg_bbc_token'])

export function SettingsPanel({ api, containerApi, params }: IDockviewPanelProps<PanelParams>) {
  const workspace = useWorkspace()
  const { isOperador } = useSession()
  const pinned = params?.panel === 'settings' ? params.section : undefined
  // Lo elige el bloque Proveedor (053 D2): lo guardado, o lo que se está eligiendo.
  const [chosenProvider, setChosenProvider] = useState<VcsProvider | null>(null)

  useEffect(() => {
    if (pinned !== undefined) return
    const title = sectionSpec(workspace.section).title
    if (api.title !== title) api.setTitle(title)
  }, [api, pinned, workspace.section])

  if (workspace.status === 'loading') {
    return (
      <div className="panel-scroll" aria-busy="true">
        <Skeleton active title paragraph={{ rows: 6 }} />
        <Skeleton active title paragraph={{ rows: 4 }} />
      </div>
    )
  }

  if (workspace.status === 'error' || workspace.document === null) {
    return (
      <div className="panel-scroll">
        <Alert
          type="error"
          showIcon
          title="La configuración no está disponible"
          description={workspace.loadError ?? 'No se pudo leer la configuración.'}
          action={
            <Button size="small" onClick={workspace.reload}>
              Reintentar
            </Button>
          }
        />
      </div>
    )
  }

  const engine = selectedEngine(workspace.values)
  const deployment = workspace.document.deployment ?? { announced: false, items: [] }
  const announcedProvider = selectedProvider(deployment.items)
  const provider = chosenProvider ?? announcedProvider
  const sectionId = pinned ?? workspace.section
  const { items, searching } = listRows(workspace.rows, {
    section: sectionId,
    query: workspace.query,
    engine,
    provider,
  })
  const deployItems = deploymentItems(deployment.items, {
    section: sectionId,
    query: workspace.query,
    provider,
  }).items.filter(
    // El bloque Proveedor ya los enseña (053 D5): lo guardado y lo que está en marcha.
    // Solo si leyó data/stack.env; si no, la ficha es lo único que queda.
    (item) =>
      searching || sectionId !== 'repositorio' || chosenProvider === null || !PROVIDER_ITEMS.has(item.name),
  )
  const section = sectionSpec(sectionId)
  const nodes = nodeRows(items)
  const registry = items.filter((row) => row.name === 'models_registry')
  const generic = items.filter((row) => !row.composite && !nodes.some((node) => node.name === row.name))
  return (
    <div className="setting-sheet">
      <Flex className="setting-sheet__toolbar" align="center" gap={8} wrap>
        <Input
          allowClear
          style={{ width: 280, maxWidth: '100%' }}
          prefix={<SearchOutlined />}
          name="buscar-parametro"
          autoComplete="off"
          placeholder="Nombre o clave"
          aria-label="Buscar parámetro"
          value={workspace.query}
          onChange={(event) => workspace.setQuery(event.target.value)}
        />
        <Tooltip title="Log del arranque de contenedores">
          <Button
            icon={<FileTextOutlined />}
            style={{ marginLeft: 'auto' }}
            onClick={() => openStackLog(containerApi, api.id)}
          >
            Log
          </Button>
        </Tooltip>
      </Flex>
      <div className="setting-sheet__body">
        {!isOperador ? (
          <Alert
            type="info"
            showIcon
            style={{ margin: '12px 0' }}
            title="Solo lectura"
            description="Puedes consultar la configuración. Publicar es del rol operador."
          />
        ) : null}
        {workspace.failure !== null ? (
          <Alert
            type="error"
            showIcon
            title={workspace.failure.title}
            description={workspace.failure.body}
            style={{ margin: '12px 0' }}
            action={
              workspace.failure.reload ? (
                <Button size="small" onClick={workspace.reload}>
                  Recargar
                </Button>
              ) : undefined
            }
          />
        ) : null}
        {!searching && sectionId === 'motor' && (pinned !== undefined || section.menu === workspace.menu) && workspace.document.engines == null ? (
          <Alert
            type="info"
            showIcon
            style={{ margin: '12px 0' }}
            title="El worker no ha anunciado sus motores"
            description="Puedes ver lo publicado. Al publicar, el servidor dirá si un motor o un modelo no se puede montar."
          />
        ) : null}
        {!searching && pinned === undefined && section.menu !== workspace.menu ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={`${MENUS.find((item) => item.id === workspace.menu)?.title ?? 'Esta pestaña'} todavía no tiene secciones.`}
          />
        ) : (
          <>
        <header className="setting-sheet__heading">
          <Typography.Title level={5} style={{ margin: 0 }}>
            {searching ? 'Resultados' : section.title}
          </Typography.Title>
          <Typography.Paragraph type="secondary" style={{ margin: '4px 0 0' }}>
            {searching
              ? `Coincidencias en todas las secciones para «${workspace.query.trim()}».`
              : section.summary}
          </Typography.Paragraph>
        </header>
        {!searching && sectionId === 'servidores' ? (
          <ServersSection dockview={containerApi} referencePanel={api.id} />
        ) : !searching && sectionId === 'arranque' ? (
          <StackSection onLaunch={() => openStackLog(containerApi, api.id)} />
        ) : !searching && sectionId === 'credenciales' ? (
          <CredentialsSection />
        ) : (
          <>
        {!searching && sectionId === 'repositorio' ? (
          <ProviderBlock announced={announcedProvider} onProvider={setChosenProvider} />
        ) : null}
        {registry.length > 0 ? (
          <div className="setting-block">
            {searching ? (
              <Typography.Text className="setting-group__label">{sectionSpec('registro').title}</Typography.Text>
            ) : null}
            {registry.map((row) => (
              <RegistrySection key={row.name} row={row} />
            ))}
          </div>
        ) : null}
        {nodes.length > 0 ? (
          <div className="setting-block">
            {searching ? (
              <Typography.Text className="setting-group__label">{sectionSpec('nodos').title}</Typography.Text>
            ) : null}
            <NodesSection rows={nodes} onHelp={(role) => openNodeHelp(containerApi, api.id, role)} />
          </div>
        ) : null}
        {generic.length === 0 && nodes.length === 0 && deployItems.length === 0 && registry.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={searching ? 'Ningún parámetro coincide.' : 'Esta sección no tiene parámetros.'}
          />
        ) : generic.length === 0 && nodes.length === 0 ? null : (
          settingGroups(generic, searching).map((group) => {
            const titleId = `grupo-${group.key.replace(/[^a-z0-9]+/gi, '-')}`
            return (
              <section
                key={group.key}
                className="setting-block"
                aria-labelledby={group.title !== null ? titleId : undefined}
              >
                {group.title !== null ? (
                  <Typography.Text id={titleId} className="setting-group__label">
                    {group.title}
                  </Typography.Text>
                ) : null}
                <Card variant="outlined" className="setting-group" styles={{ body: { padding: 0 } }}>
                  {group.rows.map((row) => (
                    <SettingRow
                      key={row.name}
                      row={row}
                      value={workspace.values[row.name]}
                      initial={workspace.document?.initial[row.name]}
                      changed={workspace.changes.includes(row.name)}
                      awayFromPublished={
                        !isPristine(row.kind, workspace.values[row.name], workspace.document?.initial[row.name])
                      }
                      awayFromFactory={
                        workspace.document?.factory !== undefined &&
                        row.name in workspace.document.factory &&
                        !isPristine(row.kind, workspace.values[row.name], workspace.document.factory[row.name])
                      }
                      disabled={workspace.publishing || !isOperador}
                      error={workspace.issue(row)}
                      choices={choicesFor(row, workspace)}
                      otherEngine={row.otherEngine}
                      onChange={(value) => workspace.update(row.name, value)}
                      onRestore={() => workspace.restore(row.name)}
                      onFactory={() => workspace.toFactory(row.name)}
                      onBlur={() => workspace.touch(row.name)}
                    />
                  ))}
                </Card>
              </section>
            )
          })
        )}
        {deployItems.length > 0 ? (
          <DeploymentSection items={deployItems} announced={deployment.announced} searching={searching} />
        ) : null}
          </>
        )}
          </>
        )}
        <Typography.Paragraph type="secondary" className="setting-sheet__note">
          {!searching && sectionId === 'servidores'
            ? 'El estado se lee de Docker. El operador puede reiniciar los procesos que vuelven solos.'
            : !searching && sectionId === 'arranque'
              ? 'Guardar escribe data/stack.env. Arrancar el resto crea esos contenedores con ese fichero. El valor no vuelve en la respuesta.'
            : !searching && sectionId === 'repositorio'
              ? 'El proveedor y su token se guardan en data/stack.env con su botón. Los diales se publican. Lo que pida reiniciar sale en el panel de cambios.'
            : !searching && sectionId === 'registro'
              ? 'Publicar guarda el registro entero. Un modelo de chat sale en el desplegable de Nodos en cuanto está en el registro, aunque el worker no haya anunciado.'
            : !searching && sectionId === 'credenciales'
              ? 'Guardar no publica estos valores. Un campo vacío no borra nada. El token de Bitbucket, mientras esté sustituido, gana al del arranque.'
            : !searching && section.menu === 'parametros'
              ? 'Publicar guarda estos parámetros. Un secreto sigue en el entorno y solo dice si está puesto. Lo que dice «al volver a arrancar» no cambia el proceso que ya está en marcha.'
              : 'Publicar vale para las próximas revisiones. Una revisión en curso conserva la versión con la que empezó. Los secretos, las direcciones y los binarios siguen en el entorno: cambiarlos aquí no los aplicaría.'}
        </Typography.Paragraph>
      </div>
    </div>
  )
}

function choicesFor(
  row: Parameters<typeof engineChoices>[0],
  workspace: ReturnType<typeof useWorkspace>,
) {
  const dynamic = engineChoices(row, workspace.document?.engines, workspace.values.models_registry)
  const options = dynamic ?? row.options
  if (options === undefined) return undefined
  return withCurrent(options, workspace.values[row.name], workspace.document?.initial[row.name])
}
