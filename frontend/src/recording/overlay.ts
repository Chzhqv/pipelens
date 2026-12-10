/**
 * What a recording shows on the map (plan "walkthrough stage 2", section 6): arrows it used,
 * with how often, arrows it never used, and calls the map has no arrow for. The extra arrows
 * live only in what the canvas draws; they never enter the flow.
 */
import { MarkerType } from '@xyflow/react'
import type { CanvasEdge } from '../flow/convert'
import type { MissedCall, Overlay } from './types'

/** Ids of the extra arrows start with this, so they can never be mistaken for map edges. */
export const MISSED_EDGE_PREFIX = 'missed:'

export const isMissedEdge = (edgeId: string) => edgeId.startsWith(MISSED_EDGE_PREFIX)

/** "3×" on an arrow the run went over three times. */
export const countLabel = (count: number) => `${count}×`

/** The class and label a recording adds to one of the map's "calls" arrows. */
export function overlayMark(edgeId: string, overlay: Overlay): { className: string; label?: string } | null {
  const count = overlay.used_edges[edgeId]
  if (count !== undefined && count > 0) return { className: 'edge-rec-used', label: countLabel(count) }
  if (overlay.unused_edges.includes(edgeId)) return { className: 'edge-rec-unused' }
  return null
}

/** Dashed arrows for missed calls whose both ends have a box. Drawn only, never saved. */
export function missedEdges(overlay: Overlay): CanvasEdge[] {
  return overlay.missed.flatMap((missed, index) =>
    missed.from_node_id && missed.to_node_id
      ? [
          {
            id: `${MISSED_EDGE_PREFIX}${index}`,
            source: missed.from_node_id,
            target: missed.to_node_id,
            type: 'tour',
            className: 'edge-calls edge-rec-missed',
            markerEnd: { type: MarkerType.ArrowClosed },
            label: countLabel(missed.count),
            selectable: false,
            deletable: false,
            focusable: false,
            reconnectable: false,
          } satisfies CanvasEdge,
        ]
      : [],
  )
}

/** "no arrow on the map" / "not on the map", for the missed list. */
export function missedReason(missed: MissedCall): string {
  return missed.reason === 'no_arrow' ? 'no arrow on the map' : 'not on the map'
}
