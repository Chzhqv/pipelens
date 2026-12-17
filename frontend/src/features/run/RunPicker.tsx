/** Which run to show: a task or a function to trace, or one of the recordings. */
import { useId, useRef, useState } from 'react'
import { useRun } from '../../model/run'
import { useWorkspace } from '../../model/workspace'
import { isActive } from '../../shared/api/recordingTypes'
import type { Recording } from '../../shared/api/types.gen'
import { ago, duration } from '../../shared/format'
import { Button } from '../../ui/Button'
import { ConfirmButton } from '../../ui/ConfirmButton'
import { TaskList } from './TaskList'

const WIDTH = 680
const ENDED: Partial<Record<Recording['status'], string>> = {
  building: 'building', running: 'running now', timeout: 'time ran out', stopped: 'stopped', failed: 'failed', limit: 'cut at the limit', build_failed: 'did not build',
}

export function RunPicker({ onRecord }: { onRecord: () => void }) {
  const graph = useWorkspace((s) => s.graph)!
  const target = useWorkspace((s) => s.target)
  const { recordings, shown, play, watch, remove } = useRun()
  const menu = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const [place, setPlace] = useState({ left: 0, bottom: 0 })
  const [open, setOpen] = useState(false)
  const id = useId()

  const hide = () => menu.current?.hidePopover?.()
  const pick = (act: () => Promise<void>) => {
    hide()
    void act()
  }
  const toggle = () => {
    const at = button.current!.getBoundingClientRect()
    setPlace({ left: Math.max(12, Math.min(at.left, window.innerWidth - WIDTH - 12)), bottom: window.innerHeight - at.top + 6 })
    menu.current?.togglePopover?.()
  }
  return (
    <>
      <Button ref={button} look="solid" icon="trace" aria-haspopup="dialog" aria-expanded={open} aria-controls={id} onClick={toggle}>{shown ? 'Other run' : 'Show a run'}</Button>
      <div ref={menu} id={id} popover="auto" className="pl run-menu" role="dialog" aria-label="Choose a run" style={{ ...place, width: WIDTH }} onToggle={(event) => setOpen(event.newState === 'open')}>
        {open && <TaskList graph={graph} chosen={target.kind === 'function' ? graph.functions[target.index].id : null} onPick={hide} />}
        <section>
          <h3>Recordings</h3>
          <p>Real runs of the project, with real times.</p>
          <ul>
            {recordings.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => pick(() => (isActive(r.status) ? watch(r) : play(r)))}>
                  <code>{r.command || 'no arguments'}</code>
                  <span>{[ENDED[r.status], r.duration_ms !== null && duration(r.duration_ms * 1000), ago(r.started_at)].filter(Boolean).join(', ')}</span>
                </button>
                {!isActive(r.status) && <ConfirmButton icon="trash" name={`Delete the recording of ${r.command}`} question="Delete it?" onConfirm={() => void remove(r)} />}
              </li>
            ))}
            {recordings.length === 0 && <li className="run-menu-none">None yet.</li>}
          </ul>
          <Button icon="record" look="solid" onClick={() => { hide(); onRecord() }}>Record a run…</Button>
        </section>
      </div>
    </>
  )
}
