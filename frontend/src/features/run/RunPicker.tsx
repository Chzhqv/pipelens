/** Which run to show: a trace from a function, or one of the recordings. */
import { useId, useMemo, useRef, useState } from 'react'
import { reach } from '../../model/graph'
import { useRun } from '../../model/run'
import { useWorkspace } from '../../model/workspace'
import { isActive } from '../../shared/api/recordingTypes'
import type { Recording } from '../../shared/api/types.gen'
import { ago, duration, plural } from '../../shared/format'
import { Button } from '../../ui/Button'
import { ConfirmButton } from '../../ui/ConfirmButton'

const WIDTH = 560
const ENDED: Partial<Record<Recording['status'], string>> = {
  building: 'building', running: 'running now', timeout: 'time ran out', stopped: 'stopped', failed: 'failed', limit: 'cut at the limit', build_failed: 'did not build',
}

export function RunPicker({ onRecord }: { onRecord: () => void }) {
  const graph = useWorkspace((s) => s.graph)!
  const target = useWorkspace((s) => s.target)
  const { starts, recordings, shown, trace, play, watch, remove } = useRun()
  const menu = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const [place, setPlace] = useState({ left: 0, bottom: 0 })
  const [open, setOpen] = useState(false)
  const id = useId()

  const chosen = target.kind === 'function' ? starts.find((s) => s.function === graph.functions[target.index].id) : undefined
  // The entry points, the ones that lead through most of the code first.
  const entries = useMemo(
    () =>
      starts
        .filter((s) => s.reasons.length > 0)
        .map((s) => ({ ...s, reach: reach(graph, graph.functionById.get(s.function) ?? -1) }))
        .sort((a, b) => b.reach - a.reach),
    [graph, starts],
  ).filter((s) => s.function !== chosen?.function)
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
        <section>
          <h3>Trace a call</h3>
          <p>Follows the calls as the code is written. Nothing is run.</p>
          <ul>
            {[...(chosen ? [chosen] : []), ...entries].slice(0, 40).map((s) => {
              const f = graph.functions[graph.functionById.get(s.function) ?? -1]
              return (
                <li key={s.function}>
                  <button type="button" onClick={() => pick(() => trace(s.function, f?.name ?? s.label))}>
                    <code>{f?.name ?? s.label}</code><span>{s === chosen ? 'the chosen function' : `${'reach' in s ? `${plural(s.reach as number, 'function')}, ` : ''}${s.reasons[0]}`}</span>
                  </button>
                </li>
              )
            })}
            {!chosen && entries.length === 0 && <li className="run-menu-none">Choose a function first, then trace from it.</li>}
          </ul>
        </section>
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
