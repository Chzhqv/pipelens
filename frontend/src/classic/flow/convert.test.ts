// Flow <-> canvas conversion must not lose anything.
import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { canvasToFlow, flowToCanvas } from './convert'
import type { Flow } from '../../shared/api/types.gen'

const samplesDir = resolve(import.meta.dirname, '../../../../samples/flows')
const samples = readdirSync(samplesDir).filter((f) => f.endsWith('.json'))
const load = (name: string) => JSON.parse(readFileSync(resolve(samplesDir, name), 'utf8')) as Flow

describe('flowToCanvas / canvasToFlow', () => {
  it.each(samples)('round-trips %s', (name) => {
    expect(canvasToFlow(flowToCanvas(load(name)))).toEqual(load(name))
  })

  it('turns ports into edge handles', () => {
    const { edges } = flowToCanvas(load('qa_simple.json'))
    expect(edges[0]).toMatchObject({ source: 'in', sourceHandle: 'question', target: 'p1', targetHandle: 'question' })
  })

  it('saves the position React Flow holds, not the old one', () => {
    const canvas = flowToCanvas(load('qa_simple.json'))
    canvas.nodes[0] = { ...canvas.nodes[0], position: { x: 7, y: 9 } }
    expect(canvasToFlow(canvas).nodes[0].position).toEqual({ x: 7, y: 9 })
  })

  it('does not leak React Flow fields into the saved file', () => {
    const canvas = flowToCanvas(load('qa_simple.json'))
    canvas.nodes[0] = { ...canvas.nodes[0], selected: true, dragging: false, measured: { width: 1, height: 1 } }
    expect(canvasToFlow(canvas)).toEqual(load('qa_simple.json'))
  })
})
