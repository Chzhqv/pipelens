// The port rules must agree with backend/pipelens/flow/validate.py.
import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { FlowNode } from './model'
import { PIPELINE_NODE_TYPES } from './model'
import { newNode } from './newNode'
import { PORT_COMPAT, portCompatible, templateVariables, withDerivedPorts } from './ports'
import type { Flow } from '../../shared/api/types.gen'

const root = resolve(import.meta.dirname, '../../../..')
const samplesDir = resolve(root, 'samples/flows')

/** Read the PORT_COMPAT table out of the Python source. */
function backendCompat(): Record<string, string[]> {
  const python = readFileSync(resolve(root, 'backend/pipelens/flow/validate.py'), 'utf8')
  const table = /PORT_COMPAT[^=]*=\s*\{([\s\S]*?)\n\}/.exec(python)![1]
  return Object.fromEntries(
    [...table.matchAll(/"(\w+)": frozenset\(\{([^}]*)\}\)/g)].map((m) => [m[1], [...m[2].matchAll(/\w+/g)].map(String).sort()]),
  )
}

describe('port compatibility', () => {
  it('is the same table as the backend', () => {
    const mine = Object.fromEntries(Object.entries(PORT_COMPAT).map(([k, v]) => [k, [...v].sort()]))
    expect(mine).toEqual(backendCompat())
  })

  it('refuses text -> documents and allows documents -> json', () => {
    expect(portCompatible('text', 'documents')).toBe(false)
    expect(portCompatible('documents', 'json')).toBe(true)
    expect(portCompatible('json', 'documents')).toBe(false)
  })
})

describe('templateVariables', () => {
  it.each([
    ['Question: {{ question }}', ['question']],
    ['{{ b }} {{ a }} {{ b }}', ['b', 'a']],
    ['{{ user.name | upper }}', ['user']],
    ['{% for d in docs %}- {{ d.text }} {{ loop.index }}{% endfor %}', ['docs']],
    ['{% if x is defined and y == "z" %}{{ x }}{% else %}no{% endif %}', ['x', 'y']],
    ['{% set total = a + b %}{{ total }}', ['a', 'b']],
    ['{{ items | join(", ") }} {{ n | round(precision=2) }}', ['items', 'n']],
    ['{# {{ hidden }} #} plain {text}', []],
    ['half typed {{ que', []],
  ])('%s', (template, expected) => {
    expect(templateVariables(template)).toEqual(expected)
  })
})

describe('withDerivedPorts', () => {
  const samples = readdirSync(samplesDir).filter((f) => f.endsWith('.json'))
  const normal = (node: FlowNode) => ({
    inputs: (node.inputs ?? []).map((p) => `${p.name}:${p.type}`).sort(),
    outputs: (node.outputs ?? []).map((p) => `${p.name}:${p.type}`),
  })

  it.each(samples)('agrees with the stored ports in %s', (name) => {
    const flow = JSON.parse(readFileSync(resolve(samplesDir, name), 'utf8')) as Flow
    for (const node of flow.nodes) expect(normal(withDerivedPorts(node)), node.id).toEqual(normal(node))
  })

  it('makes one input per prompt variable, including those in the system message', () => {
    const node = newNode('prompt', 'p', { x: 0, y: 0 }) as Extract<FlowNode, { type: 'prompt' }>
    const next = withDerivedPorts({ ...node, settings: { template: '{{ q }}', system: 'Be {{ tone }}', as_messages: false } })
    expect(next.inputs?.map((p) => p.name)).toEqual(['q', 'tone'])
    expect(next.outputs).toEqual([{ name: 'prompt', type: 'text' }])
  })

  it('reads http variables from url, body and header values', () => {
    const node = newNode('http', 'h', { x: 0, y: 0 }) as Extract<FlowNode, { type: 'http' }>
    const settings = { url: 'https://x/{{ a }}', body: '{{ b }}', headers: { K: '{{ c }}' } }
    expect(withDerivedPorts({ ...node, settings }).inputs?.map((p) => p.name)).toEqual(['a', 'b', 'c'])
  })

  it('keeps a hand-picked port type', () => {
    const node = newNode('prompt', 'p', { x: 0, y: 0 })
    const withDocs = { ...node, inputs: [{ name: 'question', type: 'documents' as const }] }
    expect(withDerivedPorts(withDocs).inputs).toEqual(withDocs.inputs)
  })

  it.each(PIPELINE_NODE_TYPES)('a new %s node is already consistent', (type) => {
    const node = newNode(type, 'n', { x: 0, y: 0 })
    expect(withDerivedPorts(node)).toEqual(node)
  })
})
