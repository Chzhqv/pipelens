/** The settings form for each node type. */
import type { ReactNode } from 'react'
import type { FlowNode, NodeType } from '../flow/model'
import { DEFAULT_MODEL, nextId } from '../flow/newNode'
import { PORT_TYPES } from '../flow/ports'
import type { Port } from '../../shared/api/types.gen'
import { type NodePatch } from '../store/flowStore'
import { Checkbox, Field, NumberInput, Rows, Select, TextArea, TextInput } from './fields'
import { formatValue, parseEnvNames, parseTyped, parseValue, toPortName } from './values'
import { CODE_WARNING } from './warnings'

type NodeOf<T extends NodeType> = Extract<FlowNode, { type: T }>

interface FormProps<T extends NodeType> {
  node: NodeOf<T>
  onChange: (patch: NodePatch) => void
}

/** Returns a function that changes some settings and keeps the rest. */
function settingsSetter<T extends NodeType>({ node, onChange }: FormProps<T>) {
  return (changes: Partial<NonNullable<NodeOf<T>['settings']>>) =>
    onChange({ settings: { ...node.settings, ...changes } as FlowNode['settings'] })
}

const freeName = (prefix: string, names: string[]) => nextId(prefix, names)

function InputForm(props: FormProps<'input'>) {
  const set = settingsSetter(props)
  const { fields } = props.node.settings
  return (
    <Rows
      items={[...fields]}
      minimum={1}
      addLabel="Add field"
      newItem={() => ({ name: freeName('field', fields.map((f) => f.name)), type: 'text' as const, default: '' })}
      onChange={(next) => set({ fields: next as NodeOf<'input'>['settings']['fields'] })}
    >
      {(field, update) => (
        <>
          <TextInput label="Field name" value={field.name} onCommit={(v) => update({ ...field, name: toPortName(v) })} />
          <Select label="Field type" value={field.type ?? 'text'} options={PORT_TYPES} onChange={(type) => update({ ...field, type })} />
          <TextInput
            label="Default value"
            placeholder="default"
            value={formatValue(field.default)}
            onCommit={(v) => update({ ...field, default: parseTyped(v, field.type ?? 'text') })}
          />
        </>
      )}
    </Rows>
  )
}

function PromptForm(props: FormProps<'prompt'>) {
  const set = settingsSetter(props)
  const s = props.node.settings
  return (
    <>
      <Field label="System message">
        <TextArea value={s.system ?? ''} rows={2} onCommit={(system) => set({ system })} />
      </Field>
      <Field label="Template ({{ name }} makes an input port)">
        <TextArea value={s.template} rows={6} onCommit={(template) => set({ template })} />
      </Field>
      <Checkbox label="Output chat messages" checked={s.as_messages ?? false} onChange={(as_messages) => set({ as_messages })} />
    </>
  )
}

function LlmForm(props: FormProps<'llm'>) {
  const set = settingsSetter(props)
  const s = props.node.settings ?? {}
  return (
    <>
      <Field label="Model">
        <TextInput value={s.model ?? DEFAULT_MODEL} onCommit={(model) => set({ model })} />
      </Field>
      <Field label="Temperature (0–2)">
        <NumberInput value={s.temperature ?? 0.2} min={0} max={2} onCommit={(v) => set({ temperature: v ?? 0.2 })} />
      </Field>
      <Field label="Max tokens (empty = model default)">
        <NumberInput value={s.max_tokens} min={1} integer onCommit={(max_tokens) => set({ max_tokens })} />
      </Field>
      <Field label="Retries">
        <NumberInput value={s.retries ?? 1} min={0} max={5} integer onCommit={(v) => set({ retries: v ?? 1 })} />
      </Field>
      <Field label="Timeout (seconds)">
        <NumberInput value={s.timeout_s ?? 60} min={1} max={600} onCommit={(v) => set({ timeout_s: v ?? 60 })} />
      </Field>
      <Checkbox label="JSON mode" checked={s.json_mode ?? false} onChange={(json_mode) => set({ json_mode })} />
    </>
  )
}

function RetrieverForm(props: FormProps<'retriever'>) {
  const set = settingsSetter(props)
  const s = props.node.settings
  return (
    <>
      <Field label="Collection">
        <TextInput value={s.collection} onCommit={(v) => v.trim() && set({ collection: v.trim() })} />
      </Field>
      <Field label="Top K">
        <NumberInput value={s.top_k ?? 4} min={1} max={50} integer onCommit={(v) => set({ top_k: v ?? 4 })} />
      </Field>
    </>
  )
}

function HttpForm(props: FormProps<'http'>) {
  const set = settingsSetter(props)
  const s = props.node.settings
  const headers = Object.entries(s.headers ?? {})
  return (
    <>
      <Field label="Method">
        <Select value={s.method ?? 'GET'} options={['GET', 'POST', 'PUT', 'PATCH', 'DELETE']} onChange={(method) => set({ method })} />
      </Field>
      <Field label="URL">
        <TextInput value={s.url} onCommit={(url) => url && set({ url })} />
      </Field>
      <h4>Headers</h4>
      <Rows
        items={headers}
        addLabel="Add header"
        newItem={(): [string, string] => [freeName('header', headers.map(([k]) => k)), '']}
        onChange={(next) => set({ headers: Object.fromEntries(next) })}
      >
        {([name, value], update) => (
          <>
            <TextInput label="Header name" value={name} onCommit={(v) => update([v, value])} />
            <TextInput label="Header value" value={value} onCommit={(v) => update([name, v])} />
          </>
        )}
      </Rows>
      <Field label="Body">
        <TextArea value={s.body ?? ''} onCommit={(body) => set({ body })} />
      </Field>
      <Field label="Retries">
        <NumberInput value={s.retries ?? 1} min={0} max={5} integer onCommit={(v) => set({ retries: v ?? 1 })} />
      </Field>
      <Field label="Timeout (seconds)">
        <NumberInput value={s.timeout_s ?? 30} min={1} max={600} onCommit={(v) => set({ timeout_s: v ?? 30 })} />
      </Field>
    </>
  )
}

function PortRows(props: { title: string; prefix: string; ports: Port[]; onChange: (ports: Port[]) => void }) {
  const { ports } = props
  return (
    <>
      <h4>{props.title}</h4>
      <Rows
        items={ports}
        addLabel={`Add ${props.prefix}`}
        newItem={(): Port => ({ name: freeName(props.prefix, ports.map((p) => p.name)), type: 'any' })}
        onChange={props.onChange}
      >
        {(port, update) => (
          <>
            <TextInput label={`${props.prefix} name`} value={port.name} onCommit={(v) => update({ ...port, name: toPortName(v) })} />
            <Select label={`${props.prefix} type`} value={port.type ?? 'any'} options={PORT_TYPES} onChange={(type) => update({ ...port, type })} />
          </>
        )}
      </Rows>
    </>
  )
}

function FunctionFields(props: FormProps<'code'>) {
  const set = settingsSetter(props)
  const target = props.node.settings.function ?? { import_id: '', module: '', qualname: '' }
  return (
    <>
      {(['import_id', 'module', 'qualname'] as const).map((key) => (
        <Field key={key} label={key}>
          <TextInput value={target[key]} onCommit={(v) => set({ function: { ...target, [key]: v } })} />
        </Field>
      ))}
    </>
  )
}

function CodeForm(props: FormProps<'code'>) {
  const set = settingsSetter(props)
  const s = props.node.settings
  return (
    <>
      <p className="warning">{CODE_WARNING}</p>
      {s.mode === 'function' ? (
        <FunctionFields {...props} />
      ) : (
        <Field label="Python (inputs are variables; assign a dict named outputs)">
          <TextArea value={s.code ?? ''} rows={8} onCommit={(code) => set({ code })} />
        </Field>
      )}
      <Field label="Environment variables it may read (names, separated by commas)">
        <TextInput value={(s.env ?? []).join(', ')} placeholder="none" onCommit={(v) => set({ env: parseEnvNames(v) })} />
      </Field>
      <PortRows title="Inputs" prefix="input" ports={props.node.inputs ?? []} onChange={(inputs) => props.onChange({ inputs })} />
      <PortRows title="Outputs" prefix="output" ports={props.node.outputs ?? []} onChange={(outputs) => props.onChange({ outputs })} />
      <Field label="Timeout (seconds)">
        <NumberInput value={s.timeout_s ?? 10} min={1} max={600} onCommit={(v) => set({ timeout_s: v ?? 10 })} />
      </Field>
    </>
  )
}

const OPS = ['==', '!=', '>', '<', '>=', '<=', 'contains', 'matches', 'exists'] as const

function ConditionForm(props: FormProps<'condition'>) {
  const set = settingsSetter(props)
  const s = props.node.settings
  return (
    <>
      <Field label="Combine rules with">
        <Select value={s.combine ?? 'all'} options={['all', 'any']} onChange={(combine) => set({ combine })} />
      </Field>
      <Rows
        items={[...s.rules]}
        minimum={1}
        addLabel="Add rule"
        newItem={() => ({ path: '', op: 'exists' as const })}
        onChange={(rules) => set({ rules: rules as NodeOf<'condition'>['settings']['rules'] })}
      >
        {(rule, update) => (
          <>
            <TextInput label="Path" placeholder="path (empty = value)" value={rule.path ?? ''} onCommit={(path) => update({ ...rule, path })} />
            <Select label="Operator" value={rule.op} options={OPS} onChange={(op) => update({ ...rule, op })} />
            <TextInput label="Compare to" placeholder="value" value={formatValue(rule.value)} onCommit={(v) => update({ ...rule, value: parseValue(v) })} />
          </>
        )}
      </Rows>
    </>
  )
}

function OutputForm(props: FormProps<'output'>) {
  const set = settingsSetter(props)
  const { fields } = props.node.settings
  return (
    <Rows
      items={[...fields]}
      minimum={1}
      addLabel="Add field"
      newItem={() => freeName('field', fields)}
      onChange={(next) => set({ fields: next as NodeOf<'output'>['settings']['fields'] })}
    >
      {(name, update) => <TextInput label="Output name" value={name} onCommit={(v) => update(toPortName(v))} />}
    </Rows>
  )
}

function StepInfo({ node }: FormProps<'step'>) {
  return <p>{node.settings.summary || 'A step from an imported project.'}</p>
}

const FORMS: { [T in NodeType]: (props: FormProps<T>) => ReactNode } = {
  input: InputForm,
  prompt: PromptForm,
  llm: LlmForm,
  retriever: RetrieverForm,
  http: HttpForm,
  code: CodeForm,
  condition: ConditionForm,
  output: OutputForm,
  step: StepInfo,
}

export function NodeForm({ node, onChange }: { node: FlowNode; onChange: (patch: NodePatch) => void }) {
  // FORMS maps each type to the form for that same type; TypeScript cannot see the link.
  const Form = FORMS[node.type] as (props: FormProps<NodeType>) => ReactNode
  return <Form node={node} onChange={onChange} />
}
