// The frontend side of the flow-format guard rails.
import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import Ajv2020 from 'ajv/dist/2020'
import { describe, expect, it } from 'vitest'
// @ts-expect-error plain .mjs script without types
import { generate } from '../../../scripts/gen-types.mjs'
import type { Flow } from '../../shared/api/types.gen'

const root = resolve(import.meta.dirname, '../../../..')
const schemaDir = resolve(root, 'schema')
const samplesDir = resolve(root, 'samples/flows')
const readJson = (path: string) => JSON.parse(readFileSync(path, 'utf8'))

describe('generated types', () => {
  it('types.gen.ts matches schema/*.json (run `npm run gen:types` if this fails)', async () => {
    const current = readFileSync(resolve(import.meta.dirname, '../../shared/api/types.gen.ts'), 'utf8')
    expect(current).toBe(await generate())
  })
})

describe('sample flows', () => {
  const ajv = new Ajv2020({ allErrors: true, strict: false })
  const validate = ajv.compile(readJson(resolve(schemaDir, 'flow.schema.json')))
  const samples = readdirSync(samplesDir).filter((f) => f.endsWith('.json'))

  it('there are samples', () => {
    expect(samples).toEqual(
      expect.arrayContaining(['qa_simple.json', 'rag_with_condition.json', 'http_code.json', 'map_support_bot.json']),
    )
  })

  it.each(samples)('%s matches the JSON Schema', (name) => {
    const ok = validate(readJson(resolve(samplesDir, name)))
    expect(validate.errors ?? []).toEqual([])
    expect(ok).toBe(true)
  })

  it('a flow with an unknown node type is rejected', () => {
    const flow = readJson(resolve(samplesDir, 'qa_simple.json')) as Flow
    ;(flow.nodes[0] as { type: string }).type = 'teleport'
    expect(validate(flow)).toBe(false)
  })

  it('the map sample uses calls edges and step nodes', () => {
    const map = readJson(resolve(samplesDir, 'map_support_bot.json')) as Flow
    expect(map.meta?.mode).toBe('map')
    expect(map.edges?.every((e) => e.kind === 'calls')).toBe(true)
    expect(map.nodes.every((n) => n.type === 'step')).toBe(true)
  })
})
