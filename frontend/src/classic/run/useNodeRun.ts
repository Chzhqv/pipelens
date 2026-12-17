/** The run state of one node, only while the canvas shows the flow that was run. */
import { useFlowStore } from '../store/flowStore'
import type { NodeRun } from './reducer'
import { useRunStore } from './runStore'

export function useNodeRun(nodeId: string): NodeRun | undefined {
  const flowId = useFlowStore((s) => s.doc.id)
  return useRunStore((s) => (s.flowId === flowId ? s.view.nodes[nodeId] : undefined))
}
