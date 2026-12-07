/**
 * Small form controls for the settings panel.
 *
 * Text and number boxes keep a draft and only commit it when you leave the box (or press
 * Enter). So one edit is one undo step, and half-typed template variables do not create ports.
 */
import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react'

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  )
}

function useDraft(value: string, onCommit: (value: string) => void) {
  const [state, setState] = useState({ draft: value, base: value })
  // The stored value changed (commit, undo): throw the draft away.
  if (state.base !== value) setState({ draft: value, base: value })
  const setDraft = (draft: string) => setState({ draft, base: value })

  const latest = useRef({ draft: value, value, onCommit })
  useLayoutEffect(() => {
    latest.current = { draft: state.draft, value, onCommit }
  })

  const commit = () => {
    const now = latest.current
    if (now.draft === now.value) return
    latest.current = { ...now, draft: now.value }
    now.onCommit(now.draft)
    // If the value was clamped or refused, show what is really stored.
    setState({ draft: now.value, base: now.value })
  }
  // The box can disappear without a blur event (e.g. another node gets selected).
  useEffect(() => commit, [])

  return { draft: state.draft, setDraft, commit }
}

interface TextProps {
  value: string
  onCommit: (value: string) => void
  label?: string
  placeholder?: string
}

export function TextInput({ value, onCommit, label, placeholder }: TextProps) {
  const { draft, setDraft, commit } = useDraft(value, onCommit)
  return (
    <input
      type="text"
      aria-label={label}
      placeholder={placeholder}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && commit()}
    />
  )
}

export function TextArea({ value, onCommit, label, rows = 4 }: TextProps & { rows?: number }) {
  const { draft, setDraft, commit } = useDraft(value, onCommit)
  return (
    <textarea
      aria-label={label}
      rows={rows}
      spellCheck={false}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
    />
  )
}

interface NumberProps {
  value: number | null | undefined
  /** Called with null when the box is emptied. */
  onCommit: (value: number | null) => void
  min: number
  max?: number
  integer?: boolean
}

/** A number box that keeps values inside the limits the backend accepts. */
export function NumberInput({ value, onCommit, min, max = Infinity, integer }: NumberProps) {
  const commitText = (text: string) => {
    const number = Number(text)
    if (text.trim() === '' || !Number.isFinite(number)) return onCommit(null)
    const rounded = integer ? Math.round(number) : number
    onCommit(Math.min(max, Math.max(min, rounded)))
  }
  return <TextInput value={value == null ? '' : String(value)} onCommit={commitText} />
}

export function Select<T extends string>(props: {
  value: T
  options: readonly T[]
  onChange: (value: T) => void
  label?: string
}) {
  return (
    <select aria-label={props.label} value={props.value} onChange={(e) => props.onChange(e.target.value as T)}>
      {props.options.map((option) => (
        <option key={option} value={option}>
          {option}
        </option>
      ))}
    </select>
  )
}

export function Checkbox(props: { label: string; checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className="checkbox">
      <input type="checkbox" checked={props.checked} onChange={(e) => props.onChange(e.target.checked)} />
      {props.label}
    </label>
  )
}

/** An editable list of rows with "add" and "remove". `minimum` rows can never be removed. */
export function Rows<T>(props: {
  items: T[]
  onChange: (items: T[]) => void
  newItem: () => T
  addLabel: string
  minimum?: number
  children: (item: T, update: (item: T) => void) => ReactNode
}) {
  const { items, onChange, minimum = 0 } = props
  return (
    <div className="rows">
      {items.map((item, index) => (
        // The count is part of the key so drafts reset when a row is removed.
        <div className="row" key={`${items.length}-${index}`}>
          {props.children(item, (next) => onChange(items.map((old, i) => (i === index ? next : old))))}
          <button
            type="button"
            aria-label="Remove row"
            disabled={items.length <= minimum}
            onClick={() => onChange(items.filter((_, i) => i !== index))}
          >
            ×
          </button>
        </div>
      ))}
      <button type="button" onClick={() => onChange([...items, props.newItem()])}>
        {props.addLabel}
      </button>
    </div>
  )
}
