import { describe, expect, it } from 'vitest'
import { madeUpProject } from '../shared/test/project'
import { buildGraph } from './graph'
import { computeLayout, nodeSize } from './layout'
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

  it('puts no part in front of another, seen from the front', () => {
    const { parts } = place([200, 120, 90, 60, 40, 30, 20, 10, 5, 2]).layout
    for (let a = 0; a < 10; a++) {
      for (let b = a + 1; b < 10; b++) {
        const apart = Math.hypot(parts[a * 4] - parts[b * 4], parts[a * 4 + 1] - parts[b * 4 + 1])
        expect(apart).toBeGreaterThan((parts[a * 4 + 3] + parts[b * 4 + 3]) * 1.2)
      }
    }
  })

  it('gives each group a side of its part, and its functions stay in it', () => {
    const { graph, layout } = place([150, 64], 16)
    const { groups } = layout
    expect(graph.groups.list.length).toBeGreaterThan(8)
    graph.groups.of.forEach((group, f) => expect(away(layout.nodes, f * 3, groups, group * 4)).toBeLessThanOrEqual(groups[group * 4 + 3]))
    graph.groups.list.forEach(({ part }, a) => {
      expect(away(groups, a * 4, layout.parts, part * 4) + groups[a * 4 + 3]).toBeLessThanOrEqual(layout.parts[part * 4 + 3])
      for (let b = a + 1; b < graph.groups.list.length; b++) {
        expect(away(groups, a * 4, groups, b * 4)).toBeGreaterThanOrEqual((groups[a * 4 + 3] + groups[b * 4 + 3]) * 0.999)
      }
    })
  })

  it('draws a function by its connections, on one scale for all parts', () => {
    const { graph, layout } = place([120, 4])
    graph.degree.forEach((degree, f) => {
      const same = graph.degree.indexOf(degree)
      expect(layout.sizes[f]).toBe(layout.sizes[same])
    })
    expect(nodeSize(40, 40)).toBeGreaterThan(nodeSize(10, 40) * 1.5)
    expect(nodeSize(3, 3)).toBeLessThan(nodeSize(40, 40) * 0.7) // in a tiny project nothing is huge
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
