// Editing rules: connecting, deleting, undo/redo and the dirty flag.
import { beforeEach, describe, expect, it } from 'vitest'
import { connectionProblem } from '../canvas/connect'
import { useFlowStore } from './flowStore'

const store = () => useFlowStore.getState()
const at = { x: 0, y: 0 }
const wire = (source: string, sourceHandle: string, target: string, targetHandle: string) => ({
  source,
  sourceHandle,
  target,
  targetHandle,
})

beforeEach(() => store().newFlow())

describe('connecting', () => {
  it('refuses text -> documents', () => {
    const input = store().addNode('input', at)
    const code = store().addNode('code', at)
    store().updateNode(code, { inputs: [{ name: 'docs', type: 'documents' }] })
    const ends = wire(input, 'question', code, 'docs')

    expect(connectionProblem(store().nodes, store().edges, ends)).toBe('Cannot connect text to documents.')
    store().connect(ends)
    expect(store().edges).toEqual([])
  })

  it('refuses a second edge into one input', () => {
    const first = store().addNode('input', at)
    const second = store().addNode('input', at)
    const out = store().addNode('output', at)
    store().connect(wire(first, 'question', out, 'answer'))
    store().connect(wire(second, 'question', out, 'answer'))
    expect(store().edges).toHaveLength(1)
  })

  it('refuses a loop', () => {
    const a = store().addNode('code', at)
    const b = store().addNode('code', at)
    store().connect(wire(a, 'result', b, 'value'))
    store().connect(wire(b, 'result', a, 'value'))
    store().connect(wire(a, 'result', a, 'value'))
    expect(store().edges).toHaveLength(1)
  })
})

describe('editing', () => {
  it('drops edges to a port that no longer exists', () => {
    const input = store().addNode('input', at)
    const prompt = store().addNode('prompt', at)
    store().connect(wire(input, 'question', prompt, 'question'))
    store().updateNode(prompt, { settings: { template: '{{ other }}' } })
    expect(store().edges).toEqual([])
    expect(store().nodes[1].data.node.inputs).toEqual([{ name: 'other', type: 'text' }])
  })

  it('deleting a node also deletes its edges, and one undo brings both back', () => {
    const input = store().addNode('input', at)
    const out = store().addNode('output', at)
    store().connect(wire(input, 'question', out, 'answer'))
    store().remove([input], [])
    expect(store().nodes).toHaveLength(1)
    expect(store().edges).toHaveLength(0)

    store().undo()
    expect(store().nodes).toHaveLength(2)
    expect(store().edges).toHaveLength(1)
    store().redo()
    expect(store().nodes).toHaveLength(1)
  })

  it('tracks unsaved changes', () => {
    expect(store().dirty).toBe(false)
    store().addNode('llm', at)
    expect(store().dirty).toBe(true)
    store().markSaved()
    expect(store().dirty).toBe(false)
  })

  it('an edit that changes nothing adds no undo step', () => {
    const id = store().addNode('llm', at)
    const steps = store().past.length
    store().updateNode(id, { label: 'LLM' })
    expect(store().past).toHaveLength(steps)
  })
})
