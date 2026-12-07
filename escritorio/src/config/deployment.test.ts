import { exampleDocument } from '@/config/fixture'
import { deploymentBlocks, deploymentItems, selectedProvider } from '@/config/deployment'
import type { DeploymentItem } from '@/api/types'

function row(name: string, section: string, group: string): DeploymentItem {
  return { name, label: name, help: '', section, group, kind: 'value', value: '' }
}

describe('parámetros del entorno', () => {
  const items = exampleDocument.deployment?.items ?? []

  it('en una sección enseña solo su bloque, y la búsqueda cruza todas', () => {
    expect(deploymentItems(items, { section: 'entorno', query: '' }).items.map((item) => item.name)).toEqual([
      'log_level',
      'database_url',
      'llm_api_key',
    ])
    const found = deploymentItems(items, { section: 'motor', query: 'claude' })
    expect(found.searching).toBe(true)
    expect(found.items.map((item) => item.name)).toEqual(['claude_runner_url'])
  })

  it('en una búsqueda el rótulo dice la sección y el bloque', () => {
    const matches = deploymentItems(items, { section: 'entorno', query: 'postgres' }).items
    expect(deploymentBlocks(matches, true).map((block) => block.title)).toEqual(['Entorno · Datos'])
  })

  it('esconde el bloque del otro proveedor', () => {
    const extra: DeploymentItem = {
      name: 'github_token',
      label: 'Token',
      help: 'Permite leer el repositorio y comentar. El valor no se muestra.',
      section: 'repositorio',
      group: 'GitHub',
      kind: 'secret',
      configured: true,
    }
    const all = [...items, extra]
    expect(selectedProvider(all)).toBe('twg')
    expect(
      deploymentItems(all, { section: 'repositorio', query: '', provider: 'twg' }).items.map((item) => item.name),
    ).toEqual(['vcs_provider', 'twg_bbc_token'])
  })

  it('un grupo anunciado a trozos es una sola tarjeta', () => {
    const split: DeploymentItem[] = [
      row('claude_runner_port', 'runner', 'Proceso'),
      row('claude_gateway_token', 'runner', 'Pasarela'),
      row('claude_runner_token', 'runner', 'Acceso'),
      row('claude_bin', 'runner', 'Proceso'),
      row('claude_gateway_url', 'runner', 'Pasarela'),
    ]
    const blocks = deploymentBlocks(split, false)
    expect(blocks.map((block) => block.key)).toEqual(['runner:Proceso', 'runner:Pasarela', 'runner:Acceso'])
    expect(blocks.map((block) => block.items.map((item) => item.name))).toEqual([
      ['claude_runner_port', 'claude_bin'],
      ['claude_gateway_token', 'claude_gateway_url'],
      ['claude_runner_token'],
    ])
  })

  it('un bloque no pasa de siete filas', () => {
    const blocks = deploymentBlocks(deploymentItems(items, { section: 'entorno', query: '' }).items, false)
    expect(blocks.every((block) => block.items.length <= 7 && block.items.length > 0)).toBe(true)
  })
})
