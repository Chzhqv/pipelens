// Build input → prompt → llm → output, save, "reload the page", and it is still there.
// The flow endpoints are faked here with an in-memory server that follows the flow API.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import Ajv2020 from 'ajv/dist/2020'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Flow } from '../../shared/api/types.gen'
import { autoLayout, reopenLastFlow, saveFlow, validateCurrent } from './flowActions'
import { useFlowStore } from './flowStore'

const store = () => useFlowStore.getState()
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

function fakeServer() {
  const saved = new Map<string, Flow>()
  const calls: string[] = []
  const handle = async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push(`${method} ${url}`)
    const body = init?.body ? (JSON.parse(init.body as string) as Flow) : undefined
    if (url === '/api/flows/validate') {
      return json({ ok: false, errors: [{ code: 'input_missing', message: 'Not connected.', node_id: 'llm_1' }] })
    }
    if (method === 'POST' || method === 'PUT') {
      saved.set(body!.id, body!)
      return json(body, method === 'POST' ? 201 : 200)
    }
    const flow = saved.get(url.replace('/api/flows/', ''))
    return flow ? json(flow) : json({ detail: 'not found' }, 404)
  }
  vi.stubGlobal('fetch', vi.fn(handle))
  return { saved, calls }
}

function buildQa() {
  const ids = (['input', 'prompt', 'llm', 'output'] as const).map((type, i) => store().addNode(type, { x: i * 10, y: 0 }))
  const [input, prompt, llm, output] = ids
  store().connect({ source: input, sourceHandle: 'question', target: prompt, targetHandle: 'question' })
  store().connect({ source: prompt, sourceHandle: 'prompt', target: llm, targetHandle: 'prompt' })
  store().connect({ source: llm, sourceHandle: 'text', target: output, targetHandle: 'answer' })
}

let server: ReturnType<typeof fakeServer>

beforeEach(() => {
  localStorage.clear()
  store().newFlow()
  server = fakeServer()
})
afterEach(() => vi.unstubAllGlobals())

describe('save and reload', () => {
  it('keeps the flow across a reload', async () => {
    buildQa()
    const built = store().toFlow()
    expect(built.edges).toHaveLength(3)

    await saveFlow()
    expect(store().dirty).toBe(false)
    store().newFlow() // what a fresh page starts with
    await reopenLastFlow()

    expect(store().toFlow()).toEqual(built)
  })

  it('uses POST the first time and PUT after that', async () => {
    buildQa()
    await saveFlow()
    await saveFlow()
    const id = store().doc.id
    expect(server.calls).toEqual(['POST /api/flows', `PUT /api/flows/${id}`])
  })

  it('forgets a flow the server no longer has', async () => {
    localStorage.setItem('pipelens.lastFlow', 'gone')
    await reopenLastFlow()
    expect(localStorage.getItem('pipelens.lastFlow')).toBeNull()
  })

  it('what the builder makes matches the JSON Schema', () => {
    const schema = JSON.parse(readFileSync(resolve(import.meta.dirname, '../../../../schema/flow.schema.json'), 'utf8'))
    const check = new Ajv2020({ allErrors: true, strict: false }).compile(schema)
    buildQa()
    for (const type of ['retriever', 'http', 'code', 'condition'] as const) store().addNode(type, { x: 0, y: 99 })
    check(store().toFlow())
    expect(check.errors ?? []).toEqual([])
  })
})

describe('validate and layout', () => {
  it('stores the problems, and the next edit clears them', async () => {
    buildQa()
    expect(await validateCurrent()).toBe(false)
    expect(store().problems[0].node_id).toBe('llm_1')
    store().addNode('code', { x: 0, y: 0 })
    expect(store().problems).toEqual([])
  })

  it('auto layout puts every edge left to right', async () => {
    buildQa()
    await autoLayout()
    const x = Object.fromEntries(store().nodes.map((n) => [n.id, n.position.x]))
    for (const edge of store().edges) expect(x[edge.source]).toBeLessThan(x[edge.target])
  })
})
