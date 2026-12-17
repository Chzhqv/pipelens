/** Asks for a folder or git URL, then shows the import's progress. */
import { type FormEvent, useEffect, useRef, useState } from 'react'
import type { ImportRequest, ImportStatus } from '../../shared/api/imports'
import { describeError } from '../notify/describeError'
import { SUPPORTED_LANGUAGES_TEXT } from './languages'
import { runImport } from './runImport'

const STATUS_TEXT: Record<ImportStatus, string> = {
  pending: 'Waiting to start…',
  parsing: 'Reading and parsing the code…',
  naming: 'Naming the steps…',
  done: 'Done.',
  failed: 'Failed.',
}

type Kind = 'path' | 'git_url'

export function ImportDialog({ onClose }: { onClose: () => void }) {
  const [kind, setKind] = useState<Kind>('path')
  const [location, setLocation] = useState('')
  const [snippets, setSnippets] = useState(false)
  const [python, setPython] = useState('')
  const [status, setStatus] = useState<ImportStatus | null>(null)
  const [error, setError] = useState('')
  const abort = useRef<AbortController | null>(null)
  const busy = status !== null && error === ''

  useEffect(() => () => abort.current?.abort(), [])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const request: ImportRequest = { [kind]: location.trim(), include_snippets: snippets }
    if (python.trim()) request.python_path = python.trim()
    abort.current = new AbortController()
    const { signal } = abort.current
    setError('')
    setStatus('pending')
    try {
      await runImport(request, { onStatus: setStatus, signal })
      if (!signal.aborted) onClose()
    } catch (problem) {
      if (!signal.aborted) setError(describeError(problem))
    }
  }

  return (
    <div className="overlay">
      <form role="dialog" aria-label="Import a project" className="dialog" onSubmit={submit}>
        <h2>Import a project</h2>
        <p className="hint">The code is only read, never run.</p>
        <p className="hint">{SUPPORTED_LANGUAGES_TEXT}</p>
        <fieldset disabled={busy}>
        <label className="checkbox">
          <input type="radio" name="kind" checked={kind === 'path'} onChange={() => setKind('path')} />
          Folder on this machine
        </label>
        <label className="checkbox">
          <input type="radio" name="kind" checked={kind === 'git_url'} onChange={() => setKind('git_url')} />
          Git URL
        </label>
        <label className="field">
          <span>{kind === 'path' ? 'Folder path' : 'Git URL'}</span>
          <input type="text" required value={location} onChange={(e) => setLocation(e.target.value)} />
        </label>
        <label className="checkbox">
          <input type="checkbox" checked={snippets} onChange={(e) => setSnippets(e.target.checked)} />
          Include code snippets (better names; sends code to the model)
        </label>
        <label className="field">
          <span>Python path (optional, used when running the code)</span>
          <input type="text" value={python} onChange={(e) => setPython(e.target.value)} />
        </label>
        </fieldset>
        {/* Always there, so the dialog does not jump when text appears. */}
        <div className="dialog-status">
          {busy && (
            <p role="status" className="loading">
              {STATUS_TEXT[status]}
            </p>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </div>
        <button type="submit" disabled={busy || location.trim() === ''}>
          Import
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </form>
    </div>
  )
}
