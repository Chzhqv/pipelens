import { describe, expect, it } from 'vitest'
import { madeUpProject } from '../shared/test/project'
import { buildGraph } from './graph'
import { computeLayout } from './layout'
import { layoutInput } from './layoutClient'

const place = (sizes: number[], perFile?: number) => {
  const graph = buildGraph(madeUpProject(sizes, perFile))
  return { graph, layout: computeLayout(layoutInput(graph)) }
}
const away = (a: ArrayLike<number>, i: number, b: ArrayLike<number>, j: number) => Math.hypot(a[i] - b[j], a[i + 1] - b[j + 1], a[i + 2] - b[j + 2])

describe('layout', () => {
  it('gives every function a place inside its part, also in files with many functions', () => {
    const { graph, layout } = place([120, 60, 12, 1], 90)
    expect(layout.nodes.every(Number.isFinite)).toBe(true)
    graph.partOf.forEach((part, f) => expect(away(layout.nodes, f * 3, layout.parts, part * 4)).toBeLessThanOrEqual(layout.parts[part * 4 + 3]))
  })

  it('keeps parts from running into each other', () => {
    const { layout } = place([200, 120, 90, 60, 40, 30, 20, 10, 5, 2])
    for (let a = 0; a < 10; a++) {
      for (let b = a + 1; b < 10; b++) {
        expect(away(layout.parts, a * 4, layout.parts, b * 4)).toBeGreaterThan((layout.parts[a * 4 + 3] + layout.parts[b * 4 + 3]) * 0.97)
      }
    }
  })

  it('gives the same picture every time', () => {
    const [a, b] = [place([50, 20, 8]).layout, place([50, 20, 8]).layout]
    expect(a.nodes).toEqual(b.nodes)
    expect(a.parts).toEqual(b.parts)
  })

  it('places a part of 8,000 functions without comparing all with all', () => {
    const { layout } = place([8000], 40)
    expect(layout.nodes.every(Number.isFinite)).toBe(true)
  }, 15_000)
})
