/** The frame every node shares: header, ports as React Flow handles, and a type-specific body. */
import { Handle, Position } from '@xyflow/react'
import type { ReactNode } from 'react'
import type { FlowNode } from '../flow/model'
import { NODE_TITLES } from '../flow/newNode'
import type { Port } from '../flow/types.gen'
import { useFlowStore } from '../store/flowStore'

function PortRow({ port, side }: { port: Port; side: 'in' | 'out' }) {
  const type = port.type ?? 'any'
  return (
    <div className={`port port-${side}`} title={`${port.name}: ${type}`}>
      <Handle
        type={side === 'in' ? 'target' : 'source'}
        position={side === 'in' ? Position.Left : Position.Right}
        id={port.name}
        className={`handle handle-${type}`}
      />
      <span className="port-name">{port.name}</span>
      <span className="port-type">{type}</span>
    </div>
  )
}

/** All validation messages for one node, one per line. */
function useProblemText(nodeId: string): string {
  return useFlowStore((s) =>
    s.problems
      .filter((p) => p.node_id === nodeId)
      .map((p) => p.message)
      .join('\n'),
  )
}

export function NodeShell({ node, children }: { node: FlowNode; children?: ReactNode }) {
  const problem = useProblemText(node.id)
  return (
    <div
      className={`node node-type-${node.type}${problem ? ' node-invalid' : ''}`}
      title={problem || undefined}
      data-testid={`node-${node.id}`}
    >
      <div className="node-header">
        <span className="node-kind">{NODE_TITLES[node.type]}</span>
        <span className="node-label">{node.label}</span>
      </div>
      <div className="node-ports">
        <div>{node.inputs?.map((p) => <PortRow key={p.name} port={p} side="in" />)}</div>
        <div>{node.outputs?.map((p) => <PortRow key={p.name} port={p} side="out" />)}</div>
      </div>
      {children && <div className="node-body">{children}</div>}
      {problem && <div className="node-problem">{problem}</div>}
    </div>
  )
}
