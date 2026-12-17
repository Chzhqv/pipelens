/** Changes to a part by the person: its name, its description, and whether it is shown. Kept when the project is imported again. */
import { type FormEvent, useState } from 'react'
import type { Graph } from '../../model/graph'
import { Button } from '../../ui/Button'
import { ConfirmButton } from '../../ui/ConfirmButton'
import { useEdit, withEdit } from './useEdit'

export function PartEdits({ graph, index }: { graph: Graph; index: number }) {
  const part = graph.parts[index]
  const { save, busy, failed, edits } = useEdit(graph)
  const [open, setOpen] = useState(false)
  const [name, setName] = useState(part.name)
  const [summary, setSummary] = useState(part.summary)
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    let next = edits
    if (name.trim() && name.trim() !== part.name) next = withEdit(next, { op: 'rename', part: part.key, name: name.trim() })
    if (summary.trim() !== part.summary) next = withEdit(next, { op: 'summary', part: part.key, summary: summary.trim() })
    if (next === edits || (await save(next))) setOpen(false)
  }
  const start = () => {
    setName(part.name)
    setSummary(part.summary)
    setOpen(true)
  }
  if (!open) {
    return (
      <div className="inspector-acts">
        <Button look="solid" onClick={start}>Rename or describe</Button>
        <Button disabled={busy} onClick={() => void save([...edits, { op: 'hide', part: part.key }])}>Hide</Button>
        {failed && <span role="alert">The change was not saved.</span>}
      </div>
    )
  }
  return (
    <form className="inspector-edit" onSubmit={submit}>
      <label>Name<input className="field" autoFocus value={name} maxLength={80} onChange={(event) => setName(event.target.value)} /></label>
      <label>Description<textarea className="field" rows={3} value={summary} maxLength={400} onChange={(event) => setSummary(event.target.value)} /></label>
      <div><Button look="main" type="submit" disabled={busy || !name.trim()}>{busy ? 'Saving…' : 'Save'}</Button><Button onClick={() => setOpen(false)}>Cancel</Button></div>
      {failed && <span role="alert">The change was not saved.</span>}
    </form>
  )
}

/** Puts a file into another part. */
export function MoveFile({ graph, index }: { graph: Graph; index: number }) {
  const { save, busy, failed, edits } = useEdit(graph)
  const { path, part } = graph.files[index]
  const move = (key: string) => void save([...edits.filter((e) => !(e.op === 'move' && e.path === path)), { op: 'move', path, to: key }])
  return (
    <label className="inspector-move">Part
      <select className="field" value={graph.parts[part]?.key ?? ''} disabled={busy} onChange={(event) => move(event.target.value)}>
        {graph.parts.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
      </select>
      {failed && <span role="alert">The change was not saved.</span>}
    </label>
  )
}

/** The changes made so far, with a way back. */
export function EditedParts({ graph }: { graph: Graph }) {
  const { save, busy, failed, edits } = useEdit(graph)
  const hidden = graph.raw.architecture.hidden_parts
  if (!edits.length) return null
  return (
    <div className="inspector-acts">
      {hidden.map((part) => (
        <Button key={part.key} look="solid" disabled={busy} onClick={() => void save(edits.filter((e) => !(e.op === 'hide' && e.part === part.key)))}>Show {part.name} again</Button>
      ))}
      <ConfirmButton disabled={busy} name={edits.length === 1 ? 'Undo the change' : `Undo all ${edits.length} changes`} question={edits.length === 1 ? 'Undo it?' : `Undo all ${edits.length}?`} onConfirm={() => void save([])} />
      {failed && <span role="alert">The change was not saved.</span>}
    </div>
  )
}
