/**
 * "Record a run": run the project once with the user's own command and record which of its
 * functions were called. Asks each time, with a warning that must be ticked first.
 */
import { type FormEvent, useEffect, useState } from 'react'
import { useTourStore } from '../tour/tourStore'
import { lastCommand, statusLine, useRecordingStore } from './recordingStore'
import { binsFromRefusal, isActive, RECORD_LANGUAGE_NAMES, type RecordLanguage, type RecordingRequest, type RustBuild } from './types'

export const RUN_WARNING =
  "This runs the project's own code on your computer, with your user's rights and without a sandbox. It can read and change files and use the network. Only record projects you trust."

/** Decision 8 of the Stage 4 plan: added to the warning for Rust. */
export const BUILD_WARNING = 'Recording builds the project first. Building runs its build scripts and macros.'

export const NODE_HINT = 'Start it with node directly. Needs Node 22.15 or newer.'

export const DEFAULT_TIMEOUT_S = 60
export const MIN_TIMEOUT_S = 5
export const MAX_TIMEOUT_S = 600

export const DEFAULT_BUILD_TIMEOUT_S = 300
export const MIN_BUILD_TIMEOUT_S = 5
export const MAX_BUILD_TIMEOUT_S = 1800

const ENV_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/

/** "OPENAI_API_KEY, HOME  X" → ["OPENAI_API_KEY", "HOME", "X"]. */
const parseEnvNames = (text: string) => text.split(/[\s,]+/).filter(Boolean)

/** "--features x  --release" → ["--features", "x", "--release"]: words, no shell. */
const parseWords = (text: string) => text.split(/\s+/).filter(Boolean)

/** What the command field is called and shows, per language. */
const COMMAND_FIELD: Record<RecordLanguage, { label: string; placeholder: string; hint: string }> = {
  python: {
    label: 'Command',
    placeholder: 'python app.py',
    hint: 'Runs in the project folder, as one command: no shell, so pipes and && do not work.',
  },
  node: {
    label: 'Command',
    placeholder: 'node src/cli.ts',
    hint: `${NODE_HINT} Runs in the project folder, as one command: no shell, so pipes and && do not work.`,
  },
  rust: {
    label: 'Program arguments',
    placeholder: 'e.g. Where is my order 1234?',
    hint: 'Passed to the built program, split into words; no shell. Leave empty to run it without arguments.',
  },
}

/** Parses a whole number of seconds in [min, max], or null. */
function seconds(text: string, min: number, max: number): number | null {
  const value = Number(text)
  return Number.isInteger(value) && value >= min && value <= max ? value : null
}

/** The build settings of the newest Rust recording of this import, to fill the Rust fields again. */
function lastBuild(importId: string): RustBuild | null {
  const { importId: listed, list } = useRecordingStore.getState()
  if (listed !== importId) return null
  return list.find((recording) => recording.language === 'rust' && recording.build)?.build ?? null
}

/** The fields of one language. Mounted again when the language changes, so the trust box starts empty. */
function Form({ importId, language, languages, onClose }: { importId: string; language: RecordLanguage; languages: RecordLanguage[]; onClose: () => void }) {
  const rust = language === 'rust'
  const field = COMMAND_FIELD[language]
  const [before] = useState(() => (rust ? lastBuild(importId) : null))
  const [command, setCommand] = useState(() => lastCommand(importId, language))
  const [timeout, setTimeoutS] = useState(String(DEFAULT_TIMEOUT_S))
  const [previews, setPreviews] = useState(false)
  const [envText, setEnvText] = useState('')
  const [bin, setBin] = useState(before?.bin ?? '')
  const [buildArgs, setBuildArgs] = useState(before?.args?.join(' ') ?? '')
  const [buildTimeout, setBuildTimeout] = useState(String(before?.time_limit_s ?? DEFAULT_BUILD_TIMEOUT_S))
  // Off each time, like the trust box: downloading is a choice made per run.
  const [allowNetwork, setAllowNetwork] = useState(false)
  const [confirmed, setConfirmed] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const starting = useRecordingStore((s) => s.starting)
  const error = useRecordingStore((s) => s.error)
  // The backend says when the package has several programs; until then there is nothing to choose.
  const bins = rust ? binsFromRefusal(error) : null
  const showBin = rust && (bins !== null || bin !== '')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const envNames = parseEnvNames(envText)
    const bad = envNames.filter((name) => !ENV_NAME.test(name))
    if (bad.length > 0) return setProblem(`Not a variable name: ${bad.join(', ')}`)
    const runLimit = seconds(timeout, MIN_TIMEOUT_S, MAX_TIMEOUT_S)
    if (runLimit === null) return setProblem(`The time limit is a whole number of seconds from ${MIN_TIMEOUT_S} to ${MAX_TIMEOUT_S}.`)
    const buildLimit = rust ? seconds(buildTimeout, MIN_BUILD_TIMEOUT_S, MAX_BUILD_TIMEOUT_S) : null
    if (rust && buildLimit === null) {
      return setProblem(`The build time limit is a whole number of seconds from ${MIN_BUILD_TIMEOUT_S} to ${MAX_BUILD_TIMEOUT_S}.`)
    }
    setProblem(null)
    const request: RecordingRequest = {
      command: command.trim(),
      confirm_runs_code: confirmed,
      timeout_s: runLimit,
      // Rust recordings have no value previews; the box is not shown.
      previews: rust ? false : previews,
      env_names: envNames,
    }
    // A Python-only map sends the Stage 2 body unchanged.
    if (languages.length > 1 || language !== 'python') request.language = language
    if (rust) {
      request.build_args = parseWords(buildArgs)
      request.build_time_limit_s = buildLimit!
      request.allow_network = allowNetwork
      if (showBin && bin) request.bin = bin
    }
    void useRecordingStore.getState().start(importId, request)
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={starting}>
        {showBin && bins && (
          <label className="field">
            Binary
            <select value={bin} onChange={(e) => setBin(e.target.value)}>
              <option value="">Choose…</option>
              {bins.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        )}
        {showBin && !bins && (
          <label className="field">
            Binary
            <input value={bin} onChange={(e) => setBin(e.target.value)} spellCheck={false} />
          </label>
        )}
        <label className="field">
          {field.label}
          <input value={command} onChange={(e) => setCommand(e.target.value)} placeholder={field.placeholder} spellCheck={false} />
        </label>
        <p className="hint">{field.hint}</p>
        {rust && (
          <>
            <label className="field">
              Extra cargo build arguments (optional)
              <input value={buildArgs} onChange={(e) => setBuildArgs(e.target.value)} placeholder="e.g. --features cli" spellCheck={false} />
            </label>
            <label className="field">
              Build time limit (seconds)
              <input
                type="number"
                min={MIN_BUILD_TIMEOUT_S}
                max={MAX_BUILD_TIMEOUT_S}
                value={buildTimeout}
                onChange={(e) => setBuildTimeout(e.target.value)}
              />
            </label>
            <label>
              <input type="checkbox" checked={allowNetwork} onChange={(e) => setAllowNetwork(e.target.checked)} /> Let cargo download dependencies
            </label>
          </>
        )}
        <label className="field">
          Time limit (seconds)
          <input type="number" min={MIN_TIMEOUT_S} max={MAX_TIMEOUT_S} value={timeout} onChange={(e) => setTimeoutS(e.target.value)} />
        </label>
        {!rust && (
          <label>
            <input type="checkbox" checked={previews} onChange={(e) => setPreviews(e.target.checked)} /> Store short previews of values
          </label>
        )}
        <label className="field">
          Environment variables to pass
          <input value={envText} onChange={(e) => setEnvText(e.target.value)} placeholder="e.g. OPENAI_API_KEY" spellCheck={false} />
        </label>
        <p className="hint">Names only, separated by spaces. The run gets their values; they are never stored.</p>
        <p className="warning">{rust ? `${RUN_WARNING} ${BUILD_WARNING}` : RUN_WARNING}</p>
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
        <button type="submit" disabled={!confirmed || (!rust && !command.trim()) || (showBin && !bin) || starting}>
          {starting ? 'Starting…' : 'Start'}
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  )
}

/** "Language" first when the map has more than one recordable language; then that language's form. */
function LanguageForm({ importId, languages, onClose }: { importId: string; languages: RecordLanguage[]; onClose: () => void }) {
  const [language, setLanguage] = useState<RecordLanguage>(languages[0] ?? 'python')
  const starting = useRecordingStore((s) => s.starting)
  return (
    <>
      {languages.length > 1 && (
        <fieldset className="record-language" disabled={starting}>
          <legend>Language</legend>
          {languages.map((choice) => (
            <label key={choice}>
              <input
                type="radio"
                name="record-language"
                value={choice}
                checked={language === choice}
                onChange={() => {
                  setLanguage(choice)
                  useRecordingStore.setState({ error: null })
                }}
              />{' '}
              {RECORD_LANGUAGE_NAMES[choice]}
            </label>
          ))}
        </fieldset>
      )}
      <Form key={language} importId={importId} language={language} languages={languages} onClose={onClose} />
    </>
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
  const building = useRecordingStore((s) => s.current?.status === 'building')
  const error = useRecordingStore((s) => s.error)
  const elapsed = useElapsed(startedAt)
  const [stopping, setStopping] = useState(false)
  return (
    <>
      {command && (
        <p>
          <code>{command}</code>
        </p>
      )}
      <p role="status" className="dialog-status">
        {building ? 'Building…' : 'Recording…'} {elapsed} s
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
  const failed = recording.status === 'failed' || recording.status === 'build_failed'
  const buildFailed = recording.status === 'build_failed'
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
      {recording.warnings && recording.warnings.length > 0 && (
        <ul aria-label="Warnings" className="recording-warnings">
          {recording.warnings.map((warning, index) => (
            <li key={index}>{warning}</li>
          ))}
        </ul>
      )}
      {buildFailed && recording.build_log_tail && (
        <pre className="recording-stderr" aria-label="Build output">
          {recording.build_log_tail}
        </pre>
      )}
      {failed && !buildFailed && recording.stderr_tail && (
        <pre className="recording-stderr" aria-label="Error output">
          {recording.stderr_tail}
        </pre>
      )}
      <div className="dialog-buttons">
        {!buildFailed && (
          <button type="button" onClick={play} disabled={recording.event_count === 0}>
            Play it
          </button>
        )}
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

interface Choices {
  /** What this map can record, in order; more than one shows a "Language" choice. */
  languages?: RecordLanguage[]
}

export function RecordDialog({ importId, onClose, languages = ['python'] }: { importId: string; onClose: () => void } & Choices) {
  const current = useRecordingStore((s) => (s.current?.import_id === importId ? s.current : null))
  return (
    <div className="overlay">
      <div role="dialog" aria-label="Record a run" className="dialog dialog-record">
        <h2>Record a run</h2>
        {!current && <LanguageForm importId={importId} languages={languages} onClose={onClose} />}
        {current && isActive(current.status) && <Running onClose={onClose} />}
        {current && !isActive(current.status) && <Ended importId={importId} onClose={onClose} />}
      </div>
    </div>
  )
}

/** The banner button; it shows "Recording…" while a run of this import is being recorded. */
export function RecordButton({ importId, languages }: { importId: string } & Choices) {
  const [open, setOpen] = useState(false)
  const status = useRecordingStore((s) => (s.current?.import_id === importId ? s.current.status : null))
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        {status === 'building' ? 'Building…' : status === 'running' ? 'Recording…' : 'Record a run'}
      </button>
      {open && <RecordDialog importId={importId} languages={languages} onClose={() => setOpen(false)} />}
    </>
  )
}
