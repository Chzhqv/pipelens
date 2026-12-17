/** What a recording knows better than the map: calls that happened and that reading the code did not find. */
import { useId, useMemo, useRef, useState } from 'react'
import { shortName } from '../../model/graph'
import { clock, useRun } from '../../model/run'
import { type MissedCall, missedCalls } from '../../model/script'
import { useWorkspace } from '../../model/workspace'
import { plural } from '../../shared/format'
import { Button } from '../../ui/Button'

export function MissedCalls() {
  const graph = useWorkspace((s) => s.graph)!
  const script = useRun((s) => s.script)!
  const missed = useMemo(() => missedCalls(script), [script])
  const menu = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const [place, setPlace] = useState({ right: 0, bottom: 0 })
  const id = useId()
  if (!missed.length) return null
  const show = (call: MissedCall) => {
    menu.current?.hidePopover?.()
    clock.pause()
    clock.seek(script.steps[call.step].at + 1)
    useWorkspace.getState().look({ kind: 'function', index: call.to })
  }
  const toggle = () => {
    const at = button.current!.getBoundingClientRect()
    setPlace({ right: window.innerWidth - at.right, bottom: window.innerHeight - at.top + 6 })
    menu.current?.togglePopover?.()
  }
  return (
    <>
      <Button ref={button} className="run-missed" aria-haspopup="dialog" aria-controls={id} onClick={toggle}>{plural(missed.length, 'call')} not on the map</Button>
      <div ref={menu} id={id} popover="auto" className="pl run-menu is-single" role="dialog" aria-label="Calls that are not on the map" style={place}>
        <section>
          <h3>Calls that are not on the map</h3>
          <p>They happened in this run. Reading the code did not find them.</p>
          <ul>
            {missed.slice(0, 200).map((call) => (
              <li key={`${call.from}-${call.to}`}>
                <button type="button" onClick={() => show(call)}>
                  <code>{shortName(graph.functions[call.from].name)} → {shortName(graph.functions[call.to].name)}</code>
                  <span>{plural(call.count, 'time')}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  )
}
