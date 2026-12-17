// Zoom levels as pure functions: grouping, limits, open and close, merged arrows, overlay merge, zoom-to-open, layout.
import { describe, expect, it } from 'vitest'
import { flowToCanvas } from '../flow/convert'
import type { Flow } from '../../shared/api/types.gen'
import tsMap from '../importer/fixtures/support_bot_ts.map.json'
import type { Overlay } from '../recording/types'
import { bigTestMap, fileName, wideTestMap } from '../test/bigMap'
import realMap from '../tour/fixtures/support_bot.map.json'
import { placeAt } from '../tour/player'
import { styleEdges } from './edgeStyle'
import { groupEdges, summarize } from './groupEdges'
import { FRAME_HEADER, FRAME_PAD, GROUP_BOX, gridPlace, layoutGroups } from './groupLayout'
import {
  buildGroups,
  closeGroup,
  fileGroupId,
  firstStopInGroup,
  folderGroupId,
  groupLevel,
  groupToOpenOnZoom,
  groupTourMark,
  mergeEdges,
  OPEN_SCALE,
  openAround,
  ownerOf,
  visibleItems,
} from './groups'
import { bigTour } from '../test/bigMap'

const canvas = (flow: Flow) => flowToCanvas(flow)
const big = canvas(bigTestMap())
const model = buildGroups(big.nodes)!
const NONE = new Set<string>()

describe('limits', () => {
  it('40 steps or fewer: no groups; more: files; more than 40 files: folders', () => {
    expect(groupLevel(40, 40)).toBeNull()
    expect(groupLevel(41, 1)).toBe('file')
    expect(groupLevel(41, 40)).toBe('file')
    expect(groupLevel(41, 41)).toBe('folder')
  })

  it('the existing samples stay ungrouped', () => {
    expect(buildGroups(canvas(realMap as Flow).nodes)).toBeNull()
    expect(buildGroups(canvas(tsMap as Flow).nodes)).toBeNull()
  })
})

describe('grouping', () => {
  it('the 220-step map groups by file: 24 boxes, every step in one', () => {
    expect(big.nodes).toHaveLength(220)
    expect(model.level).toBe('file')
    expect(model.roots).toHaveLength(24)
    expect(model.roots.every((id) => id.startsWith('group:file:'))).toBe(true)
    const steps = model.roots.flatMap((id) => model.groups.get(id)!.steps)
    expect(new Set(steps).size).toBe(220)
    const first = model.groups.get(fileGroupId(fileName(0, 5)))!
    expect(first).toMatchObject({ name: 'mod_00.py', path: 'shop/mod_00.py', parent: null, languages: ['python'] })
    expect(first.steps[0]).toBe('s_1')
    expect(first.marks).toEqual({ entry: true, llm: false, http: false })
  })

  it('marks groups that hold an LLM or HTTP call', () => {
    const marked = (key: 'llm' | 'http') => [...model.groups.values()].filter((g) => g.marks[key]).length
    expect(marked('llm')).toBeGreaterThan(0)
    expect(marked('http')).toBeGreaterThan(0)
    const holder = model.groups.get(model.parentOf.get('s_18')!)! // s_18 is index 17: an LLM call
    expect(holder.marks.llm).toBe(true)
  })

  it('over 40 files: folders first, files inside', () => {
    const wide = buildGroups(canvas(wideTestMap()).nodes)!
    expect(wide.level).toBe('folder')
    expect(wide.roots).toHaveLength(7)
    const folder = wide.groups.get(folderGroupId('shop/api'))!
    expect(folder).toMatchObject({ level: 'folder', name: 'shop/api/', parent: null })
    expect(folder.children.every((id) => wide.groups.get(id)!.parent === folder.id)).toBe(true)
    expect([...wide.groups.values()].filter((g) => g.level === 'file')).toHaveLength(45)
    expect(ownerOf(wide, NONE, 's_1')).toBe(folderGroupId('shop'))
    const opened = new Set([folderGroupId('shop')])
    expect(ownerOf(wide, opened, 's_1')).toBe(fileGroupId('shop/mod_00.py'))
    expect(visibleItems(wide, opened).frames).toEqual([folderGroupId('shop')])
  })

  it('steps without a file stay as they are', () => {
    const flow = bigTestMap()
    flow.nodes[5] = { ...flow.nodes[5], source_refs: [] }
    const loose = buildGroups(canvas(flow).nodes)!
    expect(loose.roots).toContain('s_6')
    expect(ownerOf(loose, NONE, 's_6')).toBe('s_6')
  })
})

describe('open and close', () => {
  it('shows a collapsed group as one box and an open one as a frame around its steps', () => {
    const id = fileGroupId(fileName(0, 5))
    expect(visibleItems(model, NONE)).toEqual({ boxes: model.roots, frames: [] })
    const view = visibleItems(model, new Set([id]))
    expect(view.frames).toEqual([id])
    expect(view.boxes).toEqual(expect.arrayContaining(model.groups.get(id)!.steps))
    expect(view.boxes).toHaveLength(23 + model.groups.get(id)!.steps.length)
  })

  it('openAround opens what holds a step; closing a folder closes its files too', () => {
    const wide = buildGroups(canvas(wideTestMap()).nodes)!
    const open = openAround(wide, NONE, 's_3')
    expect([...open]).toEqual([folderGroupId(wide.groups.get(wide.parentOf.get('s_3')!)!.parent!.slice('group:folder:'.length)), wide.parentOf.get('s_3')])
    expect(openAround(wide, open, 's_3')).toBe(open)
    expect(closeGroup(wide, open, [...open][0]).size).toBe(0)
  })
})

describe('merged arrows', () => {
  it('every map arrow is kept, merged between boxes or hidden inside one, with counts', () => {
    const owner = (id: string) => ownerOf(model, NONE, id)
    const { kept, merged, hidden } = mergeEdges(big.edges, owner)
    expect(kept).toEqual([])
    expect(merged.reduce((n, m) => n + m.members.length, 0) + hidden.length).toBe(big.edges.length)
    expect(hidden.every((e) => owner(e.source) === owner(e.target))).toBe(true)
    for (const m of merged) {
      expect(m.members.every((e) => owner(e.source) === m.source && owner(e.target) === m.target)).toBe(true)
    }
    expect(new Set(merged.map((m) => m.id)).size).toBe(merged.length)
  })

  it('an open group shows its own arrows again', () => {
    const id = fileGroupId(fileName(0, 5))
    const open = new Set([id])
    const { kept } = mergeEdges(big.edges, (s) => ownerOf(model, open, s))
    const inside = big.edges.filter((e) => model.parentOf.get(e.source) === id && model.parentOf.get(e.target) === id)
    expect(inside.length).toBeGreaterThan(0)
    expect(kept).toEqual(inside)
  })

  it('a merged arrow has a count label, is dashed only when all are uncertain, and has no arrows inside a box', () => {
    const styled = styleEdges(big.edges, [], undefined)
    const drawn = groupEdges(styled, (id) => ownerOf(model, NONE, id), undefined, null)
    expect(drawn.every((e) => e.id.startsWith('merged:'))).toBe(true)
    const many = drawn.find((e) => e.label)
    if (many) expect(many.label).toMatch(/^\d+ calls$/)
    expect(drawn.every((e) => e.className!.includes('edge-merged') && e.type === 'tour')).toBe(true)
  })

  it('marks the active and visited arrows, and the groups, during a walkthrough', () => {
    const map = bigTestMap()
    const firstFile = model.groups.get(fileGroupId(fileName(0, 5)))!
    const tour = bigTour(map, ['s_1', 's_2', 's_3'])
    const place = placeAt(tour, 2)!
    const styled = styleEdges(big.edges, [], undefined, place)
    const drawn = groupEdges(styled, (id) => ownerOf(model, NONE, id), place, null)
    expect(drawn.filter((e) => e.className!.includes('edge-tour'))).toEqual([]) // both inside one box: hidden
    expect(groupTourMark(firstFile, place)).toBe('active')
    expect(groupTourMark(model.groups.get(fileGroupId(fileName(1, 5)))!, place)).toBeNull()
    expect(firstStopInGroup(tour.stops, firstFile)).toBe(0)
    // Across two files: s_1 calls the first step of the next file.
    const across = map.edges!.find((e) => e.source === 's_1' && model.parentOf.get(e.target) !== firstFile.id)!
    const crossing = bigTour(map, ['s_1', across.target])
    const placed = placeAt(crossing, 1)!
    const arrows = groupEdges(styleEdges(big.edges, [], undefined, placed), (id) => ownerOf(model, NONE, id), placed, null)
    const active = arrows.filter((e) => e.className!.includes('edge-tour-active'))
    expect(active).toHaveLength(1)
    expect((active[0].data as unknown as { tourEdges: string[] }).tourEdges).toContain(across.id)
  })

  it('merges a recording overlay: used counts add up, unused only when all are unused, missed arrows merge', () => {
    const a = fileGroupId(fileName(0, 5))
    const between = mergeEdges(big.edges, (id) => ownerOf(model, NONE, id)).merged.find((m) => m.source === a)!
    const ids = between.members.map((e) => e.id)
    const inside = big.edges.find((e) => model.parentOf.get(e.source) === a && model.parentOf.get(e.target) === a)!
    const base: Overlay = { recording_id: 'rec_1', used_edges: {}, unused_edges: [], used_nodes: [], missed: [] }
    const used: Overlay = { ...base, used_edges: { [ids[0]]: 3 }, unused_edges: ids.slice(1) }
    expect(summarize(between, undefined, used)).toMatchObject({ used: 3, unused: false })
    const unused: Overlay = { ...base, unused_edges: ids }
    expect(summarize(between, undefined, unused)).toMatchObject({ used: 0, unused: true })

    const missed: Overlay = {
      ...base,
      used_edges: { [ids[0]]: 3, [inside.id]: 7 },
      missed: [
        { caller: null, caller_name: 'a', callee: null, callee_name: 'b', file: 'x.py', line: 1, count: 2, from_node_id: 's_1', to_node_id: between.members[0].target, reason: 'no_arrow' },
        { caller: null, caller_name: 'a', callee: null, callee_name: 'c', file: 'x.py', line: 1, count: 4, from_node_id: 's_2', to_node_id: between.members[0].target, reason: 'no_arrow' },
        { caller: null, caller_name: 'a', callee: null, callee_name: 'd', file: 'x.py', line: 1, count: 5, from_node_id: 's_1', to_node_id: 's_2', reason: 'no_arrow' },
      ],
    }
    const drawn = groupEdges(styleEdges(big.edges, [], undefined, undefined, missed), (id) => ownerOf(model, NONE, id), undefined, missed)
    const arrow = drawn.find((e) => e.id === between.id)!
    expect(arrow.className).toContain('edge-rec-used')
    expect(arrow.label).toBe(ids.length > 1 ? `${ids.length} calls · 3×` : '3×')
    const missedArrows = drawn.filter((e) => e.id.startsWith('missed:'))
    expect(missedArrows).toHaveLength(1) // the one inside a box is hidden; the two between boxes are one arrow
    expect(missedArrows[0]).toMatchObject({ source: a, target: between.target, label: '6×' })
    expect(missedArrows[0].className).toContain('edge-rec-missed')
  })
})

describe('zoom to open', () => {
  const box = { id: 'g', x: 100, y: 100, width: 240, height: 96 }
  const screen = { width: 1000, height: 700 }
  it(`opens the group under the pointer at scale ${OPEN_SCALE} or more, when at least half of it is visible`, () => {
    const viewport = { x: -100, y: -100, zoom: OPEN_SCALE }
    // The box is at 25..325 x 25..145 on screen.
    expect(groupToOpenOnZoom([box], viewport, screen, { x: 100, y: 100 })).toBe('g')
    expect(groupToOpenOnZoom([box], { ...viewport, zoom: OPEN_SCALE - 0.01 }, screen, { x: 100, y: 100 })).toBeNull()
    expect(groupToOpenOnZoom([box], viewport, screen, { x: 600, y: 100 })).toBeNull()
    // Mostly off screen to the left.
    expect(groupToOpenOnZoom([box], { x: -400, y: -100, zoom: 1.5 }, screen, { x: 5, y: 60 })).toBeNull()
  })
})

describe('layout', () => {
  it('lays out open groups inside their frames and the frames among the boxes', async () => {
    const id = fileGroupId(fileName(0, 5))
    const steps = model.groups.get(id)!.steps
    const layout = await layoutGroups(model, new Set([id]), big.nodes, big.edges, gridPlace)
    expect(Object.keys(layout.frames)).toEqual([id])
    const frame = layout.frames[id]
    for (const step of steps) {
      const at = layout.positions[step]
      expect(at.x).toBeGreaterThanOrEqual(FRAME_PAD)
      expect(at.y).toBeGreaterThanOrEqual(FRAME_HEADER + FRAME_PAD)
      expect(at.x).toBeLessThan(frame.width)
      expect(at.y).toBeLessThan(frame.height)
    }
    expect(model.roots.every((r) => layout.positions[r])).toBe(true)
    expect(frame.width).toBeGreaterThan(GROUP_BOX.width)
  })

  it('uses the real auto layout by default', async () => {
    const layout = await layoutGroups(model, NONE, big.nodes, big.edges)
    expect(Object.keys(layout.positions).sort()).toEqual([...model.roots].sort())
    // Not all on one spot.
    expect(new Set(Object.values(layout.positions).map((p) => `${p.x},${p.y}`)).size).toBe(24)
  })
})
