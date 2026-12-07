/** Default settings for a node dropped from the palette. Every default parses on the backend. */
import type { FlowNode, PipelineNodeType } from './model'
import { withDerivedPorts } from './ports'

export const NODE_TITLES: Record<FlowNode['type'], string> = {
  input: 'Input',
  prompt: 'Prompt',
  llm: 'LLM',
  retriever: 'Retriever',
  http: 'HTTP',
  code: 'Code',
  condition: 'Condition',
  output: 'Output',
  step: 'Step',
}

export const DEFAULT_MODEL = 'openrouter/anthropic/claude-haiku-5.5'

type Base = Pick<FlowNode, 'id' | 'label' | 'position'>

function bareNode(type: PipelineNodeType, base: Base): FlowNode {
  switch (type) {
    case 'input':
      return { ...base, type, settings: { fields: [{ name: 'question', type: 'text', default: '' }] } }
    case 'prompt':
      return { ...base, type, settings: { template: '{{ question }}', system: '', as_messages: true } }
    case 'llm':
      return { ...base, type, settings: { model: DEFAULT_MODEL, temperature: 0.2, retries: 1, timeout_s: 60 } }
    case 'retriever':
      return { ...base, type, settings: { collection: 'docs', top_k: 4 } }
    case 'http':
      return { ...base, type, settings: { method: 'GET', url: 'https://example.com', timeout_s: 30 } }
    case 'code':
      return {
        ...base,
        type,
        inputs: [{ name: 'value', type: 'any' }],
        outputs: [{ name: 'result', type: 'any' }],
        settings: { mode: 'inline', code: 'outputs = {"result": value}', timeout_s: 10 },
      }
    case 'condition':
      return { ...base, type, settings: { rules: [{ path: '', op: 'exists' }], combine: 'all' } }
    case 'output':
      return { ...base, type, settings: { fields: ['answer'] } }
  }
}

/** The first free id like `llm_1`, `llm_2`, ... */
export function nextId(prefix: string, taken: Iterable<string>): string {
  const used = new Set(taken)
  let n = 1
  while (used.has(`${prefix}_${n}`)) n += 1
  return `${prefix}_${n}`
}

export function newNode(type: PipelineNodeType, id: string, position: FlowNode['position']): FlowNode {
  return withDerivedPorts(bareNode(type, { id, label: NODE_TITLES[type], position }))
}
