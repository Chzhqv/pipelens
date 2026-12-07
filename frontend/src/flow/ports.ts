/**
 * Port rules, mirroring backend/pipelens/flow/validate.py. Keep the two in step.
 *
 * - PORT_COMPAT: which port types may be connected (PLAN.md table 2.2).
 * - withDerivedPorts: the ports a node must have, worked out from its settings.
 */
import type { FlowNode, PortType } from './model'
import type { Port } from './types.gen'

/** source type -> target types it may connect to */
export const PORT_COMPAT: Record<PortType, readonly PortType[]> = {
  text: ['text', 'any'],
  json: ['json', 'any'],
  messages: ['messages', 'any'],
  documents: ['documents', 'json', 'any'],
  bool: ['bool', 'any'],
  any: ['text', 'json', 'messages', 'documents', 'bool', 'any'],
}

export const PORT_TYPES = Object.keys(PORT_COMPAT) as PortType[]

export function portCompatible(source: PortType, target: PortType): boolean {
  return PORT_COMPAT[source].includes(target)
}

// Words inside a template tag that are not variables.
const JINJA_WORDS = new Set([
  'and', 'or', 'not', 'in', 'is', 'if', 'else', 'elif', 'endif', 'for', 'endfor', 'set', 'endset',
  'true', 'false', 'none', 'True', 'False', 'None', 'recursive', 'raw', 'endraw', 'with', 'endwith',
  'filter', 'endfilter', 'loop', 'range', 'dict', 'lipsum', 'cycler', 'joiner', 'namespace',
])

/** The inside of every `{{ ... }}` and `{% ... %}` tag, comments removed. */
function templateTags(template: string): string[] {
  const noComments = template.replace(/\{#[\s\S]*?#\}/g, '')
  return [...noComments.matchAll(/\{\{-?([\s\S]*?)-?\}\}|\{%-?([\s\S]*?)-?%\}/g)].map((m) => m[1] ?? m[2])
}

/** Names a template defines itself (`for x in`, `set y =`), so they are not inputs. */
function localNames(tags: string[]): Set<string> {
  const names = new Set<string>()
  for (const tag of tags) {
    const match = /^\s*(?:for\s+([\w\s,]+?)\s+in\b|set\s+([\w\s,]+?)\s*(?:=|$))/.exec(tag)
    const list = match?.[1] ?? match?.[2] ?? ''
    for (const name of list.split(',')) names.add(name.trim())
  }
  return names
}

/** Variable names used in one tag. Skips attributes, filters, tests and keyword argument names. */
function namesInTag(tag: string): string[] {
  const code = tag
    .replace(/'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"/g, ' ') // string literals
    .replace(/(\.|\|\s*|\bis\s+(?:not\s+)?|^\s*filter\s+)\s*[A-Za-z_]\w*/g, ' ') // .attr, |filter, is test
    .replace(/([(,]\s*)[A-Za-z_]\w*\s*=(?!=)/g, '$1') // name=value inside a call
  return [...code.matchAll(/(?<![\w])[A-Za-z_]\w*/g)].map((m) => m[0])
}

/**
 * Variables a user must supply to render these Jinja2 templates, in order of first use.
 * A close copy of Jinja's `find_undeclared_variables`; the backend validator has the final word.
 */
export function templateVariables(...templates: string[]): string[] {
  const found = new Set<string>()
  for (const template of templates) {
    const tags = templateTags(template)
    const locals = localNames(tags)
    for (const name of tags.flatMap(namesInTag)) {
      if (!JINJA_WORDS.has(name) && !locals.has(name)) found.add(name)
    }
  }
  return [...found]
}

/** A port called `name`: keep the existing one (its type may be hand-picked) or make a new one. */
function keepPort(existing: Port[] | undefined, name: string, type: PortType): Port {
  return existing?.find((p) => p.name === name) ?? { name, type }
}

type Ports = { inputs?: Port[]; outputs?: Port[] }

function portsFor(node: FlowNode): Ports {
  switch (node.type) {
    case 'input':
      return {
        inputs: [],
        outputs: node.settings.fields.map((f) => ({ name: f.name, type: f.type ?? 'text' })),
      }
    case 'prompt': {
      const names = templateVariables(node.settings.template, node.settings.system ?? '')
      return {
        inputs: names.map((name) => keepPort(node.inputs, name, 'text')),
        outputs: [{ name: 'prompt', type: node.settings.as_messages ? 'messages' : 'text' }],
      }
    }
    case 'llm':
      return {
        inputs: [keepPort(node.inputs, 'prompt', 'any')],
        outputs: node.outputs?.length
          ? node.outputs
          : [{ name: 'text', type: 'text' }, { name: 'raw', type: 'json', required: false }],
      }
    case 'retriever':
      return {
        inputs: [keepPort(node.inputs, 'query', 'text')],
        outputs: [{ name: 'documents', type: 'documents' }],
      }
    case 'http': {
      const s = node.settings
      const names = templateVariables(s.url, s.body ?? '', ...Object.values(s.headers ?? {}))
      return {
        inputs: names.map((name) => keepPort(node.inputs, name, 'text')),
        outputs: [{ name: 'body', type: 'json' }, { name: 'status', type: 'json' }],
      }
    }
    case 'condition':
      return {
        inputs: [keepPort(node.inputs, 'value', 'any')],
        outputs: [{ name: 'true', type: 'any' }, { name: 'false', type: 'any' }],
      }
    case 'output':
      return {
        inputs: node.settings.fields.map((name) => keepPort(node.inputs, name, 'any')),
        outputs: [],
      }
    case 'code': // free-form: the user edits these ports directly
    case 'step': // map only: no ports
      return { inputs: node.inputs, outputs: node.outputs }
  }
}

/** The node with its ports recomputed from its settings. */
export function withDerivedPorts<T extends FlowNode>(node: T): T {
  return { ...node, ...portsFor(node) }
}
