/** The dock below the stage: choose a run, play it, step through it. */
import { useEffect, useState } from 'react'
import { shortName } from '../../model/graph'
import { clock, stepBy, useRun } from '../../model/run'
import { useWorkspace } from '../../model/workspace'
import { duration } from '../../shared/format'
import { isActive } from '../../shared/api/recordingTypes'
import { Button, IconButton } from '../../ui/Button'
import { useRemembered } from '../../ui/hooks'
import { Flame } from './Flame'
import { MissedCalls } from './MissedCalls'
import { RecordDialog } from './RecordDialog'
import { RunPicker } from './RunPicker'
import './run.css'

const SPEEDS = [0.1, 0.25, 0.5, 1, 2, 4, 8]
/** Slow enough to see in the windows which code is called. */
const READING_SPEED = 0.25

function Transport() {
  const [playing, setPlaying] = useState(clock.playing)
  const [speed, setSpeed] = useRemembered('speed', READING_SPEED)
  useEffect(() => {
    clock.speed = speed
  }, [speed])
  useEffect(() => clock.subscribe((_, now) => setPlaying(now)), [])
  return (
    <div className="run-transport">
      <IconButton icon="previous" name="Previous call" keys="," onClick={() => stepBy(-1)} />
      <IconButton icon={playing ? 'pause' : 'play'} name={playing ? 'Pause' : 'Play'} keys="Space" className="run-play" onClick={() => clock.toggle()} />
      <IconButton icon="next" name="Next call" keys="." onClick={() => stepBy(1)} />
      <select className="run-speed" aria-label="Speed" value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>
        {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
      </select>
    </div>
  )
}

/** Where the run is now: the calls that are open, the innermost last. */
function Present() {
  const graph = useWorkspace((s) => s.graph)!
  const look = useWorkspace((s) => s.look)
  const script = useRun((s) => s.script)!
  const at = useRun((s) => s.step)
  const step = script.steps[at]
  if (!step) return <p className="run-present"><span>Not started</span></p>
  const stack: number[] = []
  for (const s of script.steps.slice(0, at + 1)) {
    if (s.kind === 'outside') continue
    stack.length = Math.min(stack.length, s.depth)
    if (s.kind === 'call') stack.push(s.node)
  }
  return (
    <div className="run-present">
      <span className="run-count">{(at + 1).toLocaleString('en')} / {script.steps.length.toLocaleString('en')}{step.us !== null && <> · {duration(step.us)}</>}</span>
      <ol aria-label="Open calls">
        {stack.slice(-7).map((node, i) => <li key={i}><button type="button" onClick={() => look({ kind: 'function', index: node })}>{shortName(graph.functions[node].name)}</button></li>)}
      </ol>
      {step.kind === 'return' && <span>{shortName(graph.functions[step.node].name)} returned{step.preview && <code>{step.preview}</code>}</span>}
      {step.kind === 'error' && <span className="is-error">{shortName(graph.functions[step.node].name)} ended with {step.note}</span>}
      {step.kind === 'outside' && <span>a call leaves the project</span>}
      {step.kind === 'call' && step.preview && <code>{step.preview}</code>}
      {step.kind === 'call' && step.note && <span>{step.note}</span>}
    </div>
  )
}

export function RunDock() {
  const { script, title, loading, live, building, error, shown, recordings, close, stop } = useRun()
  const [recording, setRecording] = useState(false)
  const current = recordings.find((r) => r.id === shown)
  return (
    <section className={`dock${script ? ' is-open' : ''}`} aria-label="Run">
      <div className="dock-bar">
        {script && <Transport />}
        <RunPicker onRecord={() => setRecording(true)} />
        {shown && (
          <p className="dock-title">
            <strong>{title}</strong>
            <span>
              {loading ? 'loading…' : live ? <b className="run-live">{building ? 'building the program' : 'running'}</b> : script?.source === 'trace' ? 'worked out by reading the code, not a real run' : current?.note ?? 'a recorded run'}
              {script?.cut && `. ${script.cut}`}
            </span>
          </p>
        )}
        {!shown && <p className="dock-title"><span>See how a call travels through the code.</span></p>}
        {script && !live && <MissedCalls />}
        {live && current && isActive(current.status) && <Button look="solid" icon="stop" onClick={() => void stop(current)}>Stop the program</Button>}
        {shown && <IconButton icon="close" name="Close the run" onClick={close} />}
      </div>
      {error && <div className="dock-error" role="alert">{error}{current?.stderr_tail && <pre>{current.stderr_tail}</pre>}</div>}
      {script && <Flame />}
      {script && <Present />}
      {recording && <RecordDialog onClose={() => setRecording(false)} />}
    </section>
  )
}
