/** One small component per node type. Each shows the most useful bit of its settings. */
import { Handle, type NodeProps, Position } from '@xyflow/react'
import type { CanvasNode } from '../flow/convert'
import type { FlowNode, NodeType } from '../flow/model'
import { languageName, stepLanguage, unresolvedText } from '../importer/languages'
import { CODE_WARNING } from '../panels/warnings'
import { NodeShell } from './NodeShell'

type Props = NodeProps<CanvasNode>
type NodeOf<T extends NodeType> = Extract<FlowNode, { type: T }>

/** React Flow only mounts a component for its own node type, so this cast is safe. */
const nodeOf = <T extends NodeType>(props: Props) => props.data.node as NodeOf<T>

const short = (text: string, max = 60) => (text.length > max ? `${text.slice(0, max)}…` : text)

export function InputView(props: Props) {
  const node = nodeOf<'input'>(props)
  return <NodeShell node={node}>{node.settings.fields.length} input field(s)</NodeShell>
}

export function PromptView(props: Props) {
  const node = nodeOf<'prompt'>(props)
  return <NodeShell node={node}>{short(node.settings.template)}</NodeShell>
}

export function LlmView(props: Props) {
  const node = nodeOf<'llm'>(props)
  return <NodeShell node={node}>{node.settings?.model}</NodeShell>
}

export function RetrieverView(props: Props) {
  const node = nodeOf<'retriever'>(props)
  const { collection, top_k = 4 } = node.settings
  return <NodeShell node={node}>{`${collection} · top ${top_k}`}</NodeShell>
}

export function HttpView(props: Props) {
  const node = nodeOf<'http'>(props)
  return <NodeShell node={node}>{short(`${node.settings.method ?? 'GET'} ${node.settings.url}`)}</NodeShell>
}

export function CodeView(props: Props) {
  const node = nodeOf<'code'>(props)
  const { mode, function: target, code = '', env = [] } = node.settings
  return (
    <NodeShell node={node}>
      <div>{mode === 'function' && target ? `${target.module}.${target.qualname}` : short(code.split('\n')[0])}</div>
      <div className="warning">{CODE_WARNING}</div>
      <div>Env: {env.length > 0 ? env.join(', ') : 'none'}</div>
    </NodeShell>
  )
}

export function ConditionView(props: Props) {
  const node = nodeOf<'condition'>(props)
  const rules = node.settings.rules.map((r) => `${r.path || 'value'} ${r.op} ${r.value === undefined ? '' : JSON.stringify(r.value)}`)
  return <NodeShell node={node}>{short(rules.join(node.settings.combine === 'any' ? ' or ' : ' and '))}</NodeShell>
}

export function OutputView(props: Props) {
  const node = nodeOf<'output'>(props)
  return <NodeShell node={node}>{node.settings.fields.length} output field(s)</NodeShell>
}

const STEP_KINDS = { entry: 'Entry point', function: 'Function', llm_call: 'LLM call', http_call: 'HTTP call' }

/** Map-only node. It has no ports; the two bare handles only anchor "calls" arrows. */
export function StepView(props: Props) {
  const node = nodeOf<'step'>(props)
  const language = languageName(stepLanguage(node))
  const unresolved = node.settings.unresolved_calls ?? 0
  return (
    <>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <NodeShell node={node}>
        <div className="step-kind">
          {STEP_KINDS[node.settings.kind]}{' '}
          <span className="lang-badge" title={`Written in ${language}`}>
            {language}
          </span>
        </div>
        {node.settings.summary}
        {unresolved > 0 && (
          <div className="step-unresolved" title="Parsing could not tell where these calls go, so they have no arrows.">
            {unresolvedText(unresolved)}
          </div>
        )}
      </NodeShell>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </>
  )
}
