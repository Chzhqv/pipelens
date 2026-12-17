/**
 * How merged arrows look: one arrow between two shown boxes for every map arrow behind it, with
 * a count. A walkthrough and a recording mark it the way they mark the map arrows behind it.
 */
import { MarkerType } from '@xyflow/react'
import type { CanvasEdge } from '../flow/convert'
import { countLabel, isMissedEdge } from '../recording/overlay'
import type { Overlay } from '../recording/types'
import type { EdgeTourState } from './edgeStyle'
import { type MergedEdge, mergeEdges } from './groups'

/** What the arrows behind a merged arrow add up to. */
export interface MergedSummary {
  /** Map arrows (or missed calls) behind it. */
  count: number
  /** Dashed only when every arrow behind it is uncertain. */
  uncertain: boolean
  tour: 'active' | 'visited' | null
  /** Calls a recording saw over these arrows, summed. */
  used: number
  /** A recording never used any of them. */
  unused: boolean
  /** Missed calls (a merged missed arrow only), summed. */
  missed: number
}

export function summarize(merged: MergedEdge, tour: EdgeTourState | undefined, overlay: Overlay | null | undefined): MergedSummary {
  const ids = merged.members.map((e) => e.id)
  const used = overlay ? ids.reduce((sum, id) => sum + (overlay.used_edges[id] ?? 0), 0) : 0
  const missed = overlay
    ? ids.filter(isMissedEdge).reduce((sum, id) => sum + (overlay.missed[Number(id.slice('missed:'.length))]?.count ?? 0), 0)
    : 0
  return {
    count: ids.length,
    uncertain: merged.members.every((e) => (e.data?.edge.confidence ?? 'exact') !== 'exact'),
    tour: tour?.activeEdge && ids.includes(tour.activeEdge) ? 'active' : ids.some((id) => tour?.visitedEdges.has(id)) ? 'visited' : null,
    used,
    unused: !!overlay && used === 0 && ids.every((id) => overlay.unused_edges.includes(id)),
    missed,
  }
}

/** "4 calls" when more than one arrow is merged. */
export const mergedLabel = (count: number) => (count > 1 ? `${count} calls` : undefined)

function mergedArrow(merged: MergedEdge, tour: EdgeTourState | undefined, overlay: Overlay | null | undefined): CanvasEdge {
  const s = summarize(merged, tour, overlay)
  const missed = isMissedEdge(merged.id)
  const classes = ['edge-calls', 'edge-merged']
  if (missed) classes.push('edge-rec-missed')
  else {
    if (s.uncertain) classes.push('edge-uncertain')
    if (s.tour === 'active') classes.push('edge-tour-active')
    else if (s.tour === 'visited') classes.push('edge-tour-visited')
    if (s.used > 0) classes.push('edge-rec-used')
    else if (s.unused) classes.push('edge-rec-unused')
  }
  const parts = missed ? [countLabel(s.missed)] : [mergedLabel(s.count), s.used > 0 ? countLabel(s.used) : undefined]
  const label = parts.filter(Boolean).join(' · ')
  return {
    id: merged.id,
    source: merged.source,
    target: merged.target,
    type: 'tour',
    className: classes.join(' '),
    markerEnd: { type: MarkerType.ArrowClosed },
    // The walkthrough dot travels a merged arrow when the edge it is on is one of these.
    data: { tourEdges: merged.members.map((e) => e.id) } as unknown as CanvasEdge['data'],
    ...(label ? { label } : {}),
    selectable: false,
    deletable: false,
    focusable: false,
    reconnectable: false,
  }
}

/**
 * The arrows of the group view, from the styled arrows of the map (missed ones included): arrows
 * between shown steps as they are, merged arrows between boxes, none inside a collapsed group.
 */
export function groupEdges(
  styled: CanvasEdge[],
  owner: (id: string) => string,
  tour: EdgeTourState | undefined,
  overlay: Overlay | null | undefined,
): CanvasEdge[] {
  const { kept, merged } = mergeEdges(styled, owner)
  return [...kept, ...merged.map((m) => mergedArrow(m, tour, overlay))]
}
