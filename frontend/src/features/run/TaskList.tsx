/** What can be traced: each entry point with its tasks below it, and the web routes. */
import { useDeferredValue, useMemo, useState } from 'react'
import type { Graph } from '../../model/graph'
import { useRun } from '../../model/run'
import { type Choice, type ChoiceGroup, choicesOf, filterChoices, titleOf } from '../../model/tasks'
import { Icon } from '../../ui/Icon'
import './tasks.css'

/** With fewer lines than this there is nothing to look for. */
const WORTH_A_FILTER = 8

function Row({ choice, whole, pick }: { choice: Choice; whole: string; pick: (choice: Choice, title: string) => void }) {
  return (
    <button type="button" onClick={() => pick(choice, titleOf(choice, whole))}>
      <code>{choice.name}</code><span>{choice.detail}</span>
    </button>
  )
}

function Group({ group, open, toggle, pick }: { group: ChoiceGroup; open: boolean; toggle: () => void; pick: (choice: Choice, title: string) => void }) {
  const { whole, name, count, items } = group
  return (
    <li className="task-group">
      <div>
        {whole ? <Row choice={whole} whole={name} pick={pick} /> : <button type="button" onClick={toggle} tabIndex={-1} aria-hidden="true"><strong>{name}</strong></button>}
        {items.length > 0 && (
          <button type="button" className="task-count" aria-expanded={open} aria-label={`${name}: ${count}`} onClick={toggle}>{count}<Icon name={open ? 'down' : 'chevron'} size={14} /></button>
        )}
      </div>
      {open && items.length > 0 && (
        <ul aria-label={`${name}: ${count}`}>
          {items.map((item) => <li key={item.task?.id ?? item.start}><Row choice={item} whole={whole ? name : item.name} pick={pick} /></li>)}
        </ul>
      )}
    </li>
  )
}

export function TaskList({ graph, chosen, onPick }: { graph: Graph; chosen: string | null; onPick: () => void }) {
  const starts = useRun((s) => s.starts)
  const [text, setText] = useState('')
  const wanted = useDeferredValue(text)
  const groups = useMemo(() => choicesOf(graph, starts, chosen), [graph, starts, chosen])
  const shown = useMemo(() => filterChoices(groups, wanted), [groups, wanted])
  const [changed, setChanged] = useState<Record<string, boolean>>({})
  // The first one with tasks stands open, so that one sees what there is.
  const first = groups.find((group) => group.items.length > 0)?.id
  const isOpen = (id: string) => wanted.trim() !== '' || (changed[id] ?? id === first)
  const pick = (choice: Choice, title: string) => {
    onPick()
    void useRun.getState().trace(choice.start, title, choice.task?.id)
  }
  return (
    <section className="run-tasks">
      <h3>Trace a task</h3>
      <p>Follows the calls as the code is written. Nothing is run.</p>
      {groups.reduce((sum, group) => sum + 1 + group.items.length, 0) >= WORTH_A_FILTER && (
        <input className="field" type="search" spellCheck={false} placeholder="Filter tasks" aria-label="Filter tasks" value={text} onChange={(event) => setText(event.target.value)} />
      )}
      <ul>
        {shown.map((group) => <Group key={group.id} group={group} open={isOpen(group.id)} toggle={() => setChanged({ ...changed, [group.id]: !isOpen(group.id) })} pick={pick} />)}
        {groups.length === 0 && <li className="run-menu-none">Choose a function first, then trace from it.</li>}
        {groups.length > 0 && shown.length === 0 && <li className="run-menu-none">No task is called “{wanted}”.</li>}
      </ul>
    </section>
  )
}
