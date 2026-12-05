import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { SERVERS, serverRows, type StackReport } from '@/config/servers'

const compose = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), '../../../docker-compose.yml'),
  'utf8',
)

function composeServices(text: string): string[] {
  const lines = text.split('\n')
  const start = lines.indexOf('services:')
  const names: string[] = []
  for (const line of lines.slice(start + 1)) {
    if (/^[a-z]/.test(line)) break
    const match = /^ {2}([a-z0-9-]+):\s*$/.exec(line)
    if (match?.[1] !== undefined) names.push(match[1])
  }
  return names
}

describe('servidores', () => {
  it('explica cada servicio del compose, en el mismo orden', () => {
    expect(SERVERS.map((spec) => spec.name)).toEqual(composeServices(compose))
    for (const spec of SERVERS) {
      expect(spec.title.includes('_'), spec.name).toBe(false)
      expect(spec.help.length, spec.name).toBeGreaterThan(40)
    }
  })

  it('un contenedor que termina bien no se pinta como caída', () => {
    const report: StackReport = {
      available: true,
      services: [
        { name: 'nan-gateway-token', state: 'exited', health: '', exit_code: 0 },
        { name: 'worker', state: 'running', health: 'unhealthy', exit_code: null },
        { name: 'redis', state: 'exited', health: '', exit_code: 0 },
      ],
    }
    const rows = serverRows(report)
    expect(rows.find((row) => row.name === 'nan-gateway-token')).toMatchObject({ status: 'Hecho', tone: 'ok' })
    expect(rows.find((row) => row.name === 'worker')).toMatchObject({ status: 'No responde', tone: 'bad' })
    expect(rows.find((row) => row.name === 'redis')).toMatchObject({ status: 'Parado', tone: 'bad' })
    expect(rows.find((row) => row.name === 'api')).toMatchObject({ status: 'No creado', tone: 'warn' })
  })

  it('sin lectura se quedan los textos y no se inventa un estado', () => {
    const rows = serverRows({ available: false, services: [] })
    expect(rows).toHaveLength(SERVERS.length)
    expect(rows.every((row) => row.status === 'Sin lectura' && row.help.length > 40)).toBe(true)
  })

  it('un servicio que esta versión no nombra se añade al final', () => {
    const rows = serverRows({
      available: true,
      services: [{ name: 'nuevo', state: 'running', health: '', exit_code: null }],
    })
    expect(rows.at(-1)).toMatchObject({ name: 'nuevo', title: 'nuevo', status: 'En marcha' })
  })
})
