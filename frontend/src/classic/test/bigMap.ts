/**
 * Big maps for the zoom-level tests, built as plain data (no backend): many steps in many files,
 * with calls inside files and across them, an entry point, LLM and HTTP calls.
 */
import type { Flow, Tour, TourStop } from '../../shared/api/types.gen'

type Step = Extract<Flow['nodes'][number], { type: 'step' }>
type Edge = NonNullable<Flow['edges']>[number]

export interface BigMapShape {
  steps: number
  files: number
  folders: number
  id?: string
}

const FOLDERS = ['shop', 'shop/api', 'shop/core', 'shop/llm', 'shop/util', 'shop/jobs', 'shop/db']

/** File j of the map: "shop/api/mod_06.py". */
export const fileName = (j: number, folders: number) => `${FOLDERS[j % folders]}/mod_${String(j).padStart(2, '0')}.py`

/**
 * `steps` steps (s_1 …) in `files` files spread over `folders` folders. s_1 is the entry point;
 * every 17th step is an LLM call and every 23rd an HTTP call. Each step calls the next one in its
 * file; the first step of each file is called from the first step of the file before it; and a
 * few calls go further across files. Every 5th arrow is "likely".
 */
export function bigMap({ steps, files, folders, id = 'map_big' }: BigMapShape): Flow {
  const fileOfStep = (i: number) => Math.floor((i * files) / steps)
  const nodes: Step[] = Array.from({ length: steps }, (_, i) => {
    const file = fileName(fileOfStep(i), folders)
    const kind = i === 0 ? 'entry' : i % 17 === 0 ? 'llm_call' : i % 23 === 0 ? 'http_call' : 'function'
    const name = i === 0 ? 'main' : `fn_${i + 1}`
    const module = file.replace(/\.py$/, '').replaceAll('/', '.')
    return {
      id: `s_${i + 1}`,
      label: name,
      position: { x: (i % 20) * 300, y: Math.floor(i / 20) * 200 },
      inputs: [],
      outputs: [],
      source_refs: [{ file, line: 1 + (i % 50) * 10, end_line: 9 + (i % 50) * 10, symbol: `${module}.${name}` }],
      notes: '',
      type: 'step',
      settings: { kind, summary: `Step ${i + 1} of the generated project.`, fact_ids: [`fn:${module}.${name}`] },
    }
  })
  const edges: Edge[] = []
  const add = (from: number, to: number) => {
    const n = edges.length + 1
    edges.push({ id: `c_${n}`, kind: 'calls', source: `s_${from + 1}`, target: `s_${to + 1}`, confidence: n % 5 === 0 ? 'likely' : 'exact' })
  }
  const firstOf: number[] = []
  for (let i = 0; i < steps; i++) if (firstOf[fileOfStep(i)] === undefined) firstOf[fileOfStep(i)] = i
  for (let i = 0; i + 1 < steps; i++) if (fileOfStep(i) === fileOfStep(i + 1)) add(i, i + 1)
  for (let j = 1; j < files; j++) if (firstOf[j] !== undefined && firstOf[j - 1] !== undefined) add(firstOf[j - 1], firstOf[j])
  for (let i = 3; i < steps; i += 11) {
    const to = (i * 7 + 5) % steps
    if (fileOfStep(to) !== fileOfStep(i)) add(i, to)
  }
  return {
    schema_version: 1,
    id,
    name: 'shop',
    description: "Generated map for tests. Arrows mean 'calls', not data.",
    meta: { mode: 'map', origin: 'import', import_id: 'imp_big', best_guess: true },
    nodes,
    edges,
  }
}

/** The zoom-level test map: 220 steps in 24 files across 5 folders. */
export const bigTestMap = () => bigMap({ steps: 220, files: 24, folders: 5 })

/** Over 40 files, so folders are the first level: 90 steps in 45 files across 7 folders. */
export const wideTestMap = () => bigMap({ steps: 90, files: 45, folders: 7, id: 'map_wide' })

/** A guessed tour that follows arrows from s_1: each stop enters the target of the arrow it travels. */
export function bigTour(map: Flow, path: string[]): Tour {
  const edges = map.edges ?? []
  const stops: TourStop[] = path.map((nodeId, index) => {
    const from = index === 0 ? null : path[index - 1]
    const edge = from ? edges.find((e) => e.source === from && e.target === nodeId) : undefined
    const node = map.nodes.find((n) => n.id === nodeId)!
    const ref = node.source_refs![0]
    return {
      n: index + 1,
      kind: 'enter',
      function: `fn:${ref.symbol}`,
      node_id: nodeId,
      from_node_id: from,
      edge_id: edge?.id ?? null,
      backwards: false,
      file: ref.file,
      line: ref.line,
      depth: index,
      confidence: 'exact',
      option: null,
      seen_at: null,
      text: `Into ${node.label}.`,
    }
  })
  return { import_id: 'imp_big', start: stops[0].function, source: 'static', stops, cut: null }
}
