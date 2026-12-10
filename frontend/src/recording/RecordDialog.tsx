/**
 * "Record a run": run the project once with the user's own command and record which of its
 * functions were called. Asks each time, with a warning that must be ticked first.
 */
import { type FormEvent, useEffect, useState } from 'react'
import { useTourStore } from '../tour/tourStore'
import { lastCommand, statusLine, useRecordingStore } from './recordingStore'

export const RUN_WARNING =
  "This runs the project's own code on your computer, with your user's rights and without a sandbox. It can read and change files and use the network. Only record projects you trust."

export const DEFAULT_TIMEOUT_S = 60
export const MIN_TIMEOUT_S = 5
export const MAX_TIMEOUT_S = 600

const ENV_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/

/** "OPENAI_API_KEY, HOME  X" → ["OPENAI_API_KEY", "HOME", "X"]. */
const parseEnvNames = (text: string) => text.split(/[\s,]+/).filter(Boolean)

function Form({ importId, onClose }: { importId: string; onClose: () => void }) {
  const [command, setCommand] = useState(() => lastCommand(importId))
  const [timeout, setTimeoutS] = useState(String(DEFAULT_TIMEOUT_S))
  const [previews, setPreviews] = useState(false)
  const [envText, setEnvText] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const starting = useRecordingStore((s) => s.starting)
  const error = useRecordingStore((s) => s.error)

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const envNames = parseEnvNames(envText)
    const bad = envNames.filter((name) => !ENV_NAME.test(name))
    if (bad.length > 0) return setProblem(`Not a variable name: ${bad.join(', ')}`)
    const seconds = Number(timeout)
    if (!Number.isInteger(seconds) || seconds < MIN_TIMEOUT_S || seconds > MAX_TIMEOUT_S) {
      return setProblem(`The time limit is a whole number of seconds from ${MIN_TIMEOUT_S} to ${MAX_TIMEOUT_S}.`)
    }
    setProblem(null)
    void useRecordingStore.getState().start(importId, {
      command: command.trim(),
      confirm_runs_code: confirmed,
      timeout_s: seconds,
      previews,
      env_names: envNames,
    })
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={starting}>
        <label className="field">
          Command
          <input value={command} onChange={(e) => setCommand(e.target.value)} placeholder="python app.py" spellCheck={false} />
        </label>
        <p className="hint">Runs in the project folder, as one command: no shell, so pipes and &amp;&amp; do not work.</p>
        <label className="field">
          Time limit (seconds)
          <input type="number" min={MIN_TIMEOUT_S} max={MAX_TIMEOUT_S} value={timeout} onChange={(e) => setTimeoutS(e.target.value)} />
        </label>
        <label>
          <input type="checkbox" checked={previews} onChange={(e) => setPreviews(e.target.checked)} /> Store short previews of values
        </label>
        <label className="field">
          Environment variables to pass
          <input value={envText} onChange={(e) => setEnvText(e.target.value)} placeholder="e.g. OPENAI_API_KEY" spellCheck={false} />
        </label>
        <p className="hint">Names only, separated by spaces. The run gets their values; they are never stored.</p>
        <p className="warning">{RUN_WARNING}</p>
        <label>
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} /> I trust this project. Run it.
        </label>
      </fieldset>
      {(problem ?? error) && (
        <p role="alert" className="warning">
          {problem ?? error}
        </p>
      )}
      <div className="dialog-buttons">
        <button type="submit" disabled={!confirmed || !command.trim() || starting}>
          {starting ? 'Starting…' : 'Start'}
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  )
}

/** Whole seconds since `since`, updated every second. */
function useElapsed(since: number | null): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])
  return since === null ? 0 : Math.max(0, Math.floor((now - since) / 1000))
}

function Running({ onClose }: { onClose: () => void }) {
  const startedAt = useRecordingStore((s) => s.startedAt)
  const command = useRecordingStore((s) => s.current?.command)
  const error = useRecordingStore((s) => s.error)
  const elapsed = useElapsed(startedAt)
  const [stopping, setStopping] = useState(false)
  return (
    <>
      <p>
        <code>{command}</code>
      </p>
      <p role="status" className="dialog-status">
        Recording… {elapsed} s
      </p>
      {error && (
        <p role="alert" className="warning">
          {error}
        </p>
      )}
      <div className="dialog-buttons">
        <button
          type="button"
          disabled={stopping}
          onClick={() => {
            setStopping(true)
            void useRecordingStore.getState().stop().finally(() => setStopping(false))
          }}
        >
          {stopping ? 'Stopping…' : 'Stop'}
        </button>
        <button type="button" onClick={onClose}>
          Hide
        </button>
      </div>
      <p className="hint">Hiding this keeps the recording running.</p>
    </>
  )
}

function Ended({ importId, onClose }: { importId: string; onClose: () => void }) {
  const recording = useRecordingStore((s) => s.current)!
  const failed = recording.status === 'failed'
  const play = () => {
    const tour = useTourStore.getState()
    if (!(tour.open && tour.importId === importId)) void tour.openBar(importId)
    void useTourStore.getState().chooseRecording(recording.id)
    useRecordingStore.getState().dismiss()
    onClose()
  }
  return (
    <>
      <p role="status" className={failed ? 'dialog-status warning' : 'dialog-status'}>
        {statusLine(recording)}
      </p>
      {recording.note && <p className="recording-note">{recording.note}</p>}
      {failed && recording.stderr_tail && (
        <pre className="recording-stderr" aria-label="Error output">
          {recording.stderr_tail}
        </pre>
      )}
      <div className="dialog-buttons">
        <button type="button" onClick={play} disabled={recording.event_count === 0}>
          Play it
        </button>
        <button type="button" onClick={() => useRecordingStore.getState().dismiss()}>
          Record again
        </button>
        <button
          type="button"
          onClick={() => {
            useRecordingStore.getState().dismiss()
            onClose()
          }}
        >
          Close
        </button>
      </div>
    </>
  )
}

export function RecordDialog({ importId, onClose }: { importId: string; onClose: () => void }) {
  const current = useRecordingStore((s) => (s.current?.import_id === importId ? s.current : null))
  return (
    <div className="overlay">
      <div role="dialog" aria-label="Record a run" className="dialog dialog-record">
        <h2>Record a run</h2>
        {!current && <Form importId={importId} onClose={onClose} />}
        {current?.status === 'running' && <Running onClose={onClose} />}
        {current && current.status !== 'running' && <Ended importId={importId} onClose={onClose} />}
      </div>
    </div>
  )
}

/** The banner button; it shows "Recording…" while a run of this import is being recorded. */
export function RecordButton({ importId }: { importId: string }) {
  const [open, setOpen] = useState(false)
  const running = useRecordingStore((s) => s.current?.import_id === importId && s.current.status === 'running')
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        {running ? 'Recording…' : 'Record a run'}
      </button>
      {open && <RecordDialog importId={importId} onClose={() => setOpen(false)} />}
    </>
  )
}
