import { useEffect, useState } from 'react'
import { Alert, Card, Flex, Input, Segmented, Skeleton, Tag, Typography } from 'antd'

import { api } from '@/api/client'
import type { StackEnv, StackField } from '@/api/types'
import type { VcsProvider } from '@/config/catalog'
import {
  FACTORY_PROVIDER,
  PROVIDER_LABEL,
  PROVIDER_TOKEN,
  chooseProvider,
  savedProvider,
  setProviderToken,
  setStackEnv,
  stackEnvVersion,
  useStackDraft,
} from '@/config/stackDraft'
import { useWorkspace } from '@/config/workspace'
import { SecretTail } from '@/panels/SecretTail'
import { EXAMPLE_STACK_ENV } from '@/panels/StackSection'
import { useSession } from '@/session/session'

/**
 * Bloque Proveedor de Repositorio (053 D1–D4). La elección y el token van al
 * borrador de `data/stack.env`: salen en el panel de cambios y los escribe
 * «Publicar», con los diales. Avisa a la ficha del proveedor elegido para que
 * enseñe sus diales.
 */
export function ProviderBlock({
  announced,
  onProvider,
}: {
  announced: VcsProvider | null
  onProvider: (provider: VcsProvider | null) => void
}) {
  const workspace = useWorkspace()
  const example = workspace.mode === 'example'
  const { isOperador } = useSession()
  const { env, choice, token } = useStackDraft()
  const [loading, setLoading] = useState(env === null)

  useEffect(() => {
    if (example) {
      // El ejemplo no tiene servidor: se pinta el fichero de muestra salvo que el
      // borrador ya tenga uno (volver a la sección no lo pisa).
      if (env === null) setStackEnv(EXAMPLE_STACK_ENV)
      setLoading(false)
      return
    }
    let alive = true
    // Si entretanto «Publicar» escribió el fichero (o se salió), esta lectura es
    // más vieja y se tira. Si falla, se conserva lo leído antes: sin él, lo
    // pendiente desaparecería del panel de cambios.
    const version = stackEnvVersion()
    api
      .get<StackEnv>('/api/stack/env')
      .then((loaded) => {
        if (stackEnvVersion() === version) setStackEnv(loaded)
      })
      .catch(() => undefined)
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
    // Solo al montar (y `env` no es dependencia a propósito): después lo
    // actualiza «Publicar».
  }, [example])

  const saved = savedProvider(env)
  const current = choice ?? saved ?? announced ?? FACTORY_PROVIDER
  const locked = !isOperador || workspace.publishing

  useEffect(() => {
    onProvider(env === null ? null : current)
  }, [current, env, onProvider])

  // Al desmontarse (buscar, cambiar de sección) la ficha vuelve al proveedor
  // anunciado. La elección sigue en el panel de cambios.
  useEffect(() => () => onProvider(null), [onProvider])

  const tokenField: StackField | undefined = env?.fields.find((item) => item.name === PROVIDER_TOKEN[current])

  if (loading) {
    return <Skeleton active title paragraph={{ rows: 2 }} />
  }

  if (env === null) {
    return (
      <Alert
        type="warning"
        showIcon
        style={{ margin: '12px 0' }}
        title="No se pudo leer data/stack.env"
        description="Sin él no se puede elegir el proveedor. Los diales siguen al que está en marcha."
      />
    )
  }

  const running = announced !== null && saved !== null && announced !== saved
  return (
    <section className="setting-block" aria-labelledby="proveedor-titulo">
      <Typography.Text id="proveedor-titulo" className="setting-group__label">
        Proveedor
      </Typography.Text>
      <Card variant="outlined" className="setting-group" styles={{ body: { padding: 0 } }}>
        <article className="setting-row" data-testid="provider-choice">
          <div className="setting-row__name">
            <span className="setting-row__label">De dónde se lee el repositorio</span>
            <Typography.Text className="setting-row__key" code>
              VCS_PROVIDER
            </Typography.Text>
          </div>
          <div className="setting-row__control">
            <Flex align="center" gap={8} wrap>
              <Segmented
                aria-label="Proveedor"
                value={current}
                disabled={locked}
                // El token escrito es del proveedor de antes: elegir otro lo vacía.
                onChange={(value) => chooseProvider(value as VcsProvider)}
                options={[
                  { label: PROVIDER_LABEL.twg, value: 'twg' },
                  { label: PROVIDER_LABEL.github, value: 'github' },
                ]}
              />
              {running ? <Tag color="warning">En marcha: {PROVIDER_LABEL[announced]}</Tag> : null}
              {choice !== null && choice !== saved ? <Tag>Sin publicar</Tag> : null}
            </Flex>
          </div>
          <p className="setting-row__help">
            Se guarda en data/stack.env con «Publicar», en el panel de cambios, y cuenta al volver a crear
            los contenedores. Los diales de debajo son los del proveedor elegido.
          </p>
        </article>
        {tokenField !== undefined ? (
          <article className="setting-row" data-testid={`provider-${tokenField.name}`}>
            <div className="setting-row__name">
              <span className="setting-row__label">{tokenField.title}</span>
              <Typography.Text className="setting-row__key" code>
                {tokenField.name}
              </Typography.Text>
            </div>
            <div className="setting-row__control">
              <Flex align="center" gap={8} wrap>
                <Tag color={tokenField.set ? 'success' : 'default'}>{tokenField.set ? 'Puesto' : 'Vacío'}</Tag>
                <SecretTail tail={tokenField.tail} />
                <Input.Password
                  aria-label={tokenField.title}
                  autoComplete="new-password"
                  value={token}
                  disabled={locked}
                  placeholder={tokenField.set ? 'Dejar en blanco conserva el valor' : 'Sin configurar'}
                  onChange={(event) => setProviderToken(event.target.value)}
                  style={{ maxWidth: 360 }}
                  visibilityToggle
                />
              </Flex>
            </div>
            <p className="setting-row__help">{tokenField.help}</p>
          </article>
        ) : null}
      </Card>
    </section>
  )
}
