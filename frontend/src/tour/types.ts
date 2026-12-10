/**
 * A walkthrough (plan "walkthrough stage 1", section 2). Hand-written until the generated
 * types from schema/tour.schema.json are merged; the JSON field names are the same.
 */
export type Confidence = 'exact' | 'likely' | 'unknown'

export interface TourStop {
  n: number
  kind: 'enter' | 'external' | 'return'
  /** Fact id of the function we are in after this stop. */
  function: string
  node_id: string
  from_node_id: string | null
  /** The map edge the dot travels on; null when both functions share a box. */
  edge_id: string | null
  /** True for "return": the dot travels the edge target -> source. */
  backwards?: boolean
  file: string
  line: number
  depth: number
  confidence: Confidence
  /** [2, 3] = second of three possible targets of one call. */
  option: [number, number] | null
  seen_at: number | null
  text: string
}

export interface Tour {
  import_id: string
  start: string
  source: 'static'
  stops: TourStop[]
  cut: string | null
}

export interface TourStart {
  function: string
  node_id: string
  label: string
  reasons: string[]
}
