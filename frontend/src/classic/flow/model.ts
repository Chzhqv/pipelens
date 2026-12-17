/** Short names for the generated flow types, so other modules read easily. */
import type { Edge, Flow, Port } from '../../shared/api/types.gen'

export type FlowNode = Flow['nodes'][number]
export type NodeType = FlowNode['type']
export type FlowEdge = Edge
export type PortType = NonNullable<Port['type']>

/** Everything in a flow except its nodes and edges (id, name, meta, ...). */
export type FlowDoc = Omit<Flow, 'nodes' | 'edges'>

/** The node types a user can add to a pipeline. `step` only exists in imported maps. */
export const PIPELINE_NODE_TYPES = [
  'input',
  'prompt',
  'llm',
  'retriever',
  'http',
  'code',
  'condition',
  'output',
] as const satisfies readonly NodeType[]

export type PipelineNodeType = (typeof PIPELINE_NODE_TYPES)[number]
