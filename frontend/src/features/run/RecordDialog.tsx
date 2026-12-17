/** Run the project once with the person's own command and record its calls. Asks every time: it runs real code. */
import { type FormEvent, useEffect, useState } from 'react'
import { useRun } from '../../model/run'
import { useWorkspace } from '../../model/workspace'
import { ApiError } from '../../shared/api/client'
import { getImport } from '../../shared/api/imports'
import { startRecording } from '../../shared/api/recordings'
import { binsFromRefusal, RECORD_LANGUAGE_NAMES, type RecordLanguage } from '../../shared/api/recordingTypes'
import { Button } from '../../ui/Button'
import { Dialog } from '../../ui/Dialog'
import './record.css'

const COMMANDS: Record<RecordLanguage, { label: string; example: string; hint: string }> = {
  python: { label: 'Command', example: 'python app.py', hint: 'Runs in the project folder as one command. There is no shell, so pipes and && do not work.' },
  node: { label: 'Command', example: 'node src/cli.ts', hint: 'Start it with node directly; it needs Node 22.15 or newer. There is no shell, so pipes and && do not work.' },
  rust: { label: 'Program arguments', example: 'Where is my order?', hint: 'The project is built first, which also runs its build scripts and macros.' },
}
const BUILD_LIMIT = '300'
const words = (text: string) => text.split(/[\s,]+/).filter(Boolean)

export function RecordDialog({ onClose }: { onClose: () => void }) {
  const importId = useWorkspace((s) => s.importId)!
  const recordings = useRun((s) => s.recordings)
  const [languages, setLanguages] = useState<RecordLanguage[] | null>(null)
  const [language, setLanguage] = useState<RecordLanguage>('python')
  const [command, setCommand] = useState(recordings[0]?.command ?? '')
  const [limit, setLimit] = useState('60')
  const [names, setNames] = useState(recordings[0]?.env_names.join(' ') ?? '')
  const [previews, setPreviews] = useState(false)
  const [network, setNetwork] = useState(false)
  const [buildArgs, setBuildArgs] = useState('')
  const [buildLimit, setBuildLimit] = useState(BUILD_LIMIT)
  const [bin, setBin] = useState('')
  const [bins, setBins] = useState<string[]>([])
  const [trusted, setTrusted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [refusal, setRefusal] = useState<string | null>(null)

  useEffect(() => {
    getImport(importId).then((view) => {
      const can = (view.recordable ?? ['python']) as RecordLanguage[]
      setLanguages(can)
      if (can[0]) setLanguage(can[0])
    }, () => setLanguages(['python']))
  }, [importId])

  const field = COMMANDS[language]
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setRefusal(null)
    try {
      const recording = await startRecording(importId, {
        command: command.trim(), confirm_runs_code: trusted, timeout_s: Number(limit) || 60, previews, env_names: words(names),
        ...(language !== 'python' && { language }),
        ...(language === 'rust' && {
          allow_network: network, build_args: buildArgs.split(/\s+/).filter(Boolean), build_time_limit_s: Number(buildLimit) || Number(BUILD_LIMIT), ...(bin && { bin }),
        }),
      })
      onClose()
      void useRun.getState().loadLists()
      void useRun.getState().watch(recording)
    } catch (error) {
      const detail = error instanceof ApiError ? (error.body as { detail?: unknown } | null)?.detail : null
      const text = typeof detail === 'string' ? detail : 'The run could not be started.'
      setBins(binsFromRefusal(text) ?? [])
      setRefusal(text)
      setBusy(false)
    }
  }

  return (
    <Dialog label="Record a run" className="record" onClose={onClose}>
      <form onSubmit={submit}>
        <h2>Record a run</h2>
        {languages?.length === 0 && <p>Runs of this project’s language cannot be recorded yet.</p>}
        {languages && languages.length > 1 && (
          <label>Language
            <select className="field" value={language} onChange={(e) => setLanguage(e.target.value as RecordLanguage)}>
              {languages.map((l) => <option key={l} value={l}>{RECORD_LANGUAGE_NAMES[l]}</option>)}
            </select>
          </label>
        )}
        <label>{field.label}
          <input className="field is-code" autoFocus spellCheck={false} value={command} placeholder={field.example} onChange={(e) => setCommand(e.target.value)} />
          <small>{field.hint}</small>
        </label>
        {bins.length > 0 && (
          <label>Program
            <select className="field" value={bin} onChange={(e) => setBin(e.target.value)}>
              <option value="">Choose one</option>
              {bins.map((b) => <option key={b}>{b}</option>)}
            </select>
          </label>
        )}
        {language === 'rust' && (
          <div className="record-two">
            <label>Stop the build after (seconds)<input className="field" type="number" min={5} max={1800} value={buildLimit} onChange={(e) => setBuildLimit(e.target.value)} /></label>
            <label>Extra cargo build arguments<input className="field is-code" spellCheck={false} value={buildArgs} placeholder="--features cli" onChange={(e) => setBuildArgs(e.target.value)} /></label>
          </div>
        )}
        <div className="record-two">
          <label>Stop after (seconds)<input className="field" type="number" min={5} max={600} value={limit} onChange={(e) => setLimit(e.target.value)} /></label>
          <label>Environment variables to pass<input className="field is-code" spellCheck={false} value={names} placeholder="Names only" onChange={(e) => setNames(e.target.value)} /></label>
        </div>
        <label className="record-check"><input type="checkbox" checked={previews} onChange={(e) => setPreviews(e.target.checked)} /><span>Keep short previews of arguments and results. They may hold private data.</span></label>
        {language === 'rust' && <label className="record-check"><input type="checkbox" checked={network} onChange={(e) => setNetwork(e.target.checked)} /><span>Let cargo download missing packages.</span></label>}
        <label className="record-check is-warning">
          <input type="checkbox" checked={trusted} onChange={(e) => setTrusted(e.target.checked)} />
          <span><b>I trust this project.</b> This runs its code on this computer with my rights and without a sandbox. It can read and change files and use the network.</span>
        </label>
        {refusal && <p className="dock-error" role="alert">{refusal}</p>}
        <footer>
          <Button onClick={onClose}>Cancel</Button>
          <Button look="main" type="submit" disabled={!trusted || busy || !languages?.length || (language !== 'rust' && !command.trim())}>{busy ? 'Starting…' : 'Run and record'}</Button>
        </footer>
      </form>
    </Dialog>
  )
}
