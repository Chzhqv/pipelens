/** The frame every node shares: header, ports as React Flow handles, and a type-specific body. */
import { Handle, Position } from '@xyflow/react'
import { motion } from 'motion/react'
import type { ReactNode } from 'react'
import type { FlowNode } from '../flow/model'
import { NODE_TITLES } from '../flow/newNode'
import type { Port } from '../../shared/api/types.gen'
import { useNodeRun } from '../run/useNodeRun'
import { useFlowStore } from '../store/flowStore'
import { useTourStore } from '../tour/tourStore'
import { RunBadge } from './RunBadge'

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

/** A soft ring that grows and fades: over and over while the node runs, once per walkthrough stop. */
function Pulse({ once = false }: { once?: boolean }) {
  return (
    <motion.span
      className="pulse-ring"
      data-testid="pulse"
      initial={{ opacity: 0.9, scale: 1 }}
      animate={{ opacity: 0, scale: 1.12 }}
      transition={{ duration: 1.1, repeat: once ? 0 : Infinity }}
    />
  )
}

/** "active" (with the current stop number) or "visited" while a walkthrough is open, else null. */
function useTourMark(nodeId: string): { active: number } | 'visited' | null {
  const active = useTourStore((s) => (s.place?.activeNode === nodeId ? s.at : -1))
  const visited = useTourStore((s) => s.place?.visitedNodes.has(nodeId) ?? false)
  if (active >= 0) return { active }
  return visited ? 'visited' : null
}

export function NodeShell({ node, children }: { node: FlowNode; children?: ReactNode }) {
  const problem = useProblemText(node.id)
  const run = useNodeRun(node.id)
  const tour = useTourMark(node.id)
  const classes = [
    'node',
    `node-type-${node.type}`,
    problem && 'node-invalid',
    run && `node-${run.status}`,
    tour === 'visited' && 'node-tour-visited',
    tour && tour !== 'visited' && 'node-tour-active',
  ]
  return (
    <div
      className={classes.filter(Boolean).join(' ')}
      title={problem || run?.error?.message || undefined}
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
      {run && <RunBadge run={run} />}
      {run?.status === 'running' && <Pulse />}
      {tour && tour !== 'visited' && <Pulse key={tour.active} once />}
    </div>
  )
}
