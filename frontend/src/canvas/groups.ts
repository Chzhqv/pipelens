/**
 * Zoom levels (plan "walkthrough stage 3", section 6), as pure functions: steps grouped by the
 * file of their first source reference and, one level up, by folder; which boxes are shown for
 * a set of open groups; the merged arrows between them. Groups are a view only: nothing here
 * changes the map, and nothing is added to the flow.
 */
import type { CanvasEdge, CanvasNode } from '../flow/convert'
import { stepLanguage } from '../importer/languages'

/** A map with more steps than this opens with its files collapsed. */
export const STEP_LIMIT = 40
/** A grouped map with more files than this opens with its folders collapsed. */
export const FILE_LIMIT = 40
/** Zooming in to this scale (or more) on a collapsed group opens it. */
export const OPEN_SCALE = 1.25
/** ... when at least this part of the group's box is on screen. */
export const OPEN_VISIBLE = 0.5

export type GroupLevel = 'file' | 'folder'

export interface GroupMarks {
  entry: boolean
  llm: boolean
  http: boolean
}

export interface Group {
  id: string
  level: GroupLevel
  /** The file or folder path, relative to the imported project. */
  path: string
  /** What the box shows: the file name, or the folder path. */
  name: string
  /** The folder group a file group is in (folder level only). */
  parent: string | null
  /** Direct children, in map order: file groups for a folder, step ids for a file. */
  children: string[]
  /** Every step inside, in map order. */
  steps: string[]
  marks: GroupMarks
  /** The languages of its steps, sorted. */
  languages: string[]
}

export interface GroupModel {
  /** The top level of the view when every group is collapsed. */
  level: GroupLevel
  groups: Map<string, Group>
  /** Top-level ids in map order: groups, and steps that have no file. */
  roots: string[]
  /** Step or group id -> the group directly around it. */
  parentOf: Map<string, string>
  /** Every language in the map, sorted: a group box names its languages when there is more than one. */
  languages: string[]
}

const GROUP_PREFIX = 'group:'
export const fileGroupId = (file: string) => `${GROUP_PREFIX}file:${file}`
export const folderGroupId = (folder: string) => `${GROUP_PREFIX}folder:${folder}`
export const isGroupId = (id: string) => id.startsWith(GROUP_PREFIX)

/** The file a step belongs to: the file of its first source reference. */
export const fileOf = (node: CanvasNode): string | null => node.data.node.source_refs?.[0]?.file ?? null

/** "pkg/api/routes.py" -> "pkg/api"; a file at the top -> ".". */
export function folderOf(file: string): string {
  const slash = file.lastIndexOf('/')
  return slash < 0 ? '.' : file.slice(0, slash)
}

const languagesOf = (nodes: CanvasNode[]) =>
  [...new Set(nodes.flatMap((n) => (n.data.node.type === 'step' ? [stepLanguage(n.data.node)] : [])))].sort()

const baseName = (file: string) => file.slice(file.lastIndexOf('/') + 1)

/** null: show the map as it is (no group view at all). */
export function groupLevel(steps: number, files: number): GroupLevel | null {
  if (steps <= STEP_LIMIT) return null
  return files > FILE_LIMIT ? 'folder' : 'file'
}

function marksOf(nodes: CanvasNode[]): GroupMarks {
  const kinds = new Set(nodes.map((n) => (n.data.node.type === 'step' ? n.data.node.settings.kind : null)))
  return { entry: kinds.has('entry'), llm: kinds.has('llm_call'), http: kinds.has('http_call') }
}

/** The groups of a map, or null when the map is small enough to show as it is. */
export function buildGroups(nodes: CanvasNode[]): GroupModel | null {
  const byFile = new Map<string, CanvasNode[]>()
  for (const node of nodes) {
    const file = fileOf(node)
    if (file !== null) byFile.set(file, [...(byFile.get(file) ?? []), node])
  }
  const level = groupLevel(nodes.length, byFile.size)
  if (!level) return null

  const groups = new Map<string, Group>()
  const parentOf = new Map<string, string>()
  const roots: string[] = []
  const addRoot = (id: string) => !roots.includes(id) && roots.push(id)

  for (const [file, members] of byFile) {
    const id = fileGroupId(file)
    const folder = level === 'folder' ? folderGroupId(folderOf(file)) : null
    const steps = members.map((n) => n.id)
    groups.set(id, { id, level: 'file', path: file, name: baseName(file), parent: folder, children: steps, steps, marks: marksOf(members), languages: languagesOf(members) })
    for (const step of steps) parentOf.set(step, id)
    if (!folder) continue
    parentOf.set(id, folder)
    const existing = groups.get(folder)
    if (existing) {
      existing.children.push(id)
      existing.steps.push(...steps)
      existing.marks = mergeMarks(existing.marks, marksOf(members))
      existing.languages = [...new Set([...existing.languages, ...languagesOf(members)])].sort()
    } else {
      const path = folderOf(file)
      groups.set(folder, { id: folder, level: 'folder', path, name: `${path}/`, parent: null, children: [id], steps: [...steps], marks: marksOf(members), languages: languagesOf(members) })
    }
  }
  // Roots in map order: the outermost group of each step, or the step itself.
  for (const node of nodes) addRoot(ancestors({ parentOf } as GroupModel, node.id)[0] ?? node.id)
  return { level, groups, roots, parentOf, languages: languagesOf(nodes) }
}

const mergeMarks = (a: GroupMarks, b: GroupMarks): GroupMarks => ({ entry: a.entry || b.entry, llm: a.llm || b.llm, http: a.http || b.http })

/** The groups around a step or group, outermost first. */
export function ancestors(model: GroupModel, id: string): string[] {
  const chain: string[] = []
  for (let parent = model.parentOf.get(id); parent; parent = model.parentOf.get(parent)) chain.unshift(parent)
  return chain
}

/** The box that stands for a step (or group) in the view: its outermost collapsed group, or itself. */
export function ownerOf(model: GroupModel, open: ReadonlySet<string>, id: string): string {
  return ancestors(model, id).find((group) => !open.has(group)) ?? id
}

/** True when a step or group has its own box or frame in the view (every group around it is open). */
export const isShown = (model: GroupModel, open: ReadonlySet<string>, id: string) => ancestors(model, id).every((g) => open.has(g))

/** What sits directly inside a container: the roots for null, else the group's children. */
export const childrenOf = (model: GroupModel, container: string | null): string[] =>
  container === null ? model.roots : (model.groups.get(container)?.children ?? [])

/** The item directly inside `container` that holds `id` (or is it); null when `id` is not inside. */
export function directChild(model: GroupModel, container: string | null, id: string): string | null {
  const chain = [...ancestors(model, id), id]
  if (container === null) return chain[0]
  const at = chain.indexOf(container)
  return at < 0 || at === chain.length - 1 ? null : chain[at + 1]
}

/** Every group, outermost first. Expand all opens these. */
export const allGroups = (model: GroupModel) => [...model.groups.keys()]

/** Open a step's groups (and keep the others as they are). Returns the same set when nothing changes. */
export function openAround(model: GroupModel, open: ReadonlySet<string>, id: string): ReadonlySet<string> {
  const closed = ancestors(model, id).filter((g) => !open.has(g))
  return closed.length === 0 ? open : new Set([...open, ...closed])
}

/** Close a group and every group inside it, so it opens again the way it first looked. */
export function closeGroup(model: GroupModel, open: ReadonlySet<string>, id: string): ReadonlySet<string> {
  const inside = (g: string) => g === id || ancestors(model, g).includes(id)
  return new Set([...open].filter((g) => !inside(g)))
}

export interface ViewItems {
  /** Shown as one box: steps, and collapsed groups. */
  boxes: string[]
  /** Open groups shown as a frame around their children. */
  frames: string[]
}

/** What the view shows for a set of open groups, parents before children. */
export function visibleItems(model: GroupModel, open: ReadonlySet<string>): ViewItems {
  const result: ViewItems = { boxes: [], frames: [] }
  const walk = (ids: string[]) => {
    for (const id of ids) {
      if (model.groups.has(id) && open.has(id)) {
        result.frames.push(id)
        walk(childrenOf(model, id))
      } else result.boxes.push(id)
    }
  }
  walk(model.roots)
  return result
}

/** Arrows whose ends lie in collapsed groups, drawn as one arrow between the boxes that are shown. */
export interface MergedEdge {
  id: string
  source: string
  target: string
  /** The map's arrows (or a recording's missed arrows) behind it, in map order. */
  members: CanvasEdge[]
}

export interface MergedEdges {
  /** Arrows between two shown steps: drawn as they are. */
  kept: CanvasEdge[]
  merged: MergedEdge[]
  /** Arrows inside one collapsed group: not drawn. */
  hidden: CanvasEdge[]
}

/** Ids of merged arrows; a merged missed arrow keeps the missed prefix. */
export const mergedEdgeId = (source: string, target: string, missed: boolean) =>
  `${missed ? 'missed:' : ''}merged:${source}->${target}`

export function mergeEdges(edges: CanvasEdge[], owner: (id: string) => string): MergedEdges {
  const result: MergedEdges = { kept: [], merged: [], hidden: [] }
  const byId = new Map<string, MergedEdge>()
  for (const edge of edges) {
    const source = owner(edge.source)
    const target = owner(edge.target)
    if (source === edge.source && target === edge.target) result.kept.push(edge)
    else if (source === target) result.hidden.push(edge)
    else {
      const id = mergedEdgeId(source, target, edge.id.startsWith('missed:'))
      const found = byId.get(id)
      if (found) found.members.push(edge)
      else {
        const merged = { id, source, target, members: [edge] }
        byId.set(id, merged)
        result.merged.push(merged)
      }
    }
  }
  return result
}

/** What a walkthrough shows on a collapsed group: one of its steps is the active or a visited box. */
export function groupTourMark(
  group: Group,
  place: { activeNode: string; visitedNodes: ReadonlySet<string> } | null | undefined,
): 'active' | 'visited' | null {
  if (!place) return null
  if (group.steps.includes(place.activeNode)) return 'active'
  return group.steps.some((s) => place.visitedNodes.has(s)) ? 'visited' : null
}

/** The first stop in any step of a group, or -1. */
export const firstStopInGroup = (stops: readonly { node_id: string }[], group: Group) => {
  const steps = new Set(group.steps)
  return stops.findIndex((s) => steps.has(s.node_id))
}

export interface Rect {
  id: string
  x: number
  y: number
  width: number
  height: number
}

/**
 * The collapsed group that zooming in opens: the scale is at least OPEN_SCALE, the group's box is
 * under the focus point (where the user zoomed, in screen pixels of the canvas) and at least
 * OPEN_VISIBLE of it is on screen. Boxes are in flow coordinates. null when none.
 */
export function groupToOpenOnZoom(
  boxes: Rect[],
  viewport: { x: number; y: number; zoom: number },
  screen: { width: number; height: number },
  focus: { x: number; y: number },
): string | null {
  if (viewport.zoom < OPEN_SCALE) return null
  for (const box of boxes) {
    const left = box.x * viewport.zoom + viewport.x
    const top = box.y * viewport.zoom + viewport.y
    const width = box.width * viewport.zoom
    const height = box.height * viewport.zoom
    if (focus.x < left || focus.x > left + width || focus.y < top || focus.y > top + height) continue
    const seenWidth = Math.max(0, Math.min(left + width, screen.width) - Math.max(left, 0))
    const seenHeight = Math.max(0, Math.min(top + height, screen.height) - Math.max(top, 0))
    if (seenWidth * seenHeight >= OPEN_VISIBLE * width * height) return box.id
  }
  return null
}
