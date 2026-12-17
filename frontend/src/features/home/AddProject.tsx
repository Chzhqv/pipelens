/** Add a project: a folder or a git address. Reading it never runs its code. */
import { type FormEvent, useEffect, useState } from 'react'
import { ApiError, patiently } from '../../shared/api/client'
import { createImport, getImport, type ImportStatus } from '../../shared/api/imports'
import { Button } from '../../ui/Button'

const ASK_MS = 700
const STEPS: Array<{ status: ImportStatus; name: string }> = [
  { status: 'pending', name: 'Fetching' },
  { status: 'parsing', name: 'Reading the code' },
  { status: 'naming', name: 'Naming the steps' },
]
const isGit = (text: string) => /^(https?|ssh|git):\/\/|^git@/.test(text)
const reason = (error: unknown) => {
  const detail = error instanceof ApiError ? (error.body as { detail?: unknown } | null)?.detail : null
  return typeof detail === 'string' ? detail : 'The project could not be imported.'
}

export function AddProject({ initial, onChange }: { initial: string; onChange: () => void }) {
  const [source, setSource] = useState(initial)
  const [snippets, setSnippets] = useState(false)
  const [python, setPython] = useState('')
  const [running, setRunning] = useState<{ id: string; status: ImportStatus } | null>(null)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const id = running?.id
  useEffect(() => {
    if (!id) return
    let timer: ReturnType<typeof setTimeout>
    let wanted = true
    const ask = async () => {
      try {
        const view = await patiently(() => getImport(id))
        if (!wanted) return
        if (view.status === 'done') {
          location.hash = `#/${id}/map`
          return
        }
        if (view.status === 'failed') {
          setRunning(null)
          setError(view.error ?? 'The project could not be read.')
          onChange()
          return
        }
        setRunning({ id, status: view.status })
      } catch (problem) {
        if (!wanted) return
        setRunning(null)
        setError(reason(problem))
        return
      }
      timer = setTimeout(ask, ASK_MS)
    }
    void ask()
    return () => {
      wanted = false
      clearTimeout(timer)
    }
  }, [id, onChange])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const text = source.trim()
    if (!text || sending) return
    setError(null)
    setSending(true)
    try {
      const { import_id } = await createImport({ ...(isGit(text) ? { git_url: text } : { path: text }), include_snippets: snippets, ...(python.trim() && { python_path: python.trim() }) })
      setRunning({ id: import_id, status: 'pending' })
    } catch (problem) {
      setError(reason(problem))
    }
    setSending(false)
  }

  const at = STEPS.findIndex((s) => s.status === running?.status)
  return (
    <form className="add" onSubmit={submit}>
      <div className="add-line">
        <input className="field" autoFocus spellCheck={false} aria-label="Folder or git address" placeholder="/home/you/project or https://github.com/owner/repo" value={source} disabled={running !== null} onChange={(event) => setSource(event.target.value)} />
        <Button look="main" type="submit" disabled={!source.trim() || sending || running !== null}>Import</Button>
      </div>
      {running ? (
        <ol className="add-steps" role="status" aria-label="Import">
          {STEPS.map((step, i) => <li key={step.status} className={i < at ? 'is-done' : i === at ? 'is-now' : undefined} aria-current={i === at ? 'step' : undefined}>{step.name}</li>)}
        </ol>
      ) : (
        <>
        <label className="add-choice">
          <input type="checkbox" checked={snippets} onChange={(event) => setSnippets(event.target.checked)} />
          <span>Send code excerpts to the language model, for better names. They are not checked for secrets. Without this, only names and comments are sent.</span>
        </label>
        <details className="add-more">
          <summary>Python for recordings</summary>
          <label>
            <input className="field" spellCheck={false} aria-label="Path of the Python to use" placeholder="/home/you/project/.venv/bin/python" value={python} onChange={(event) => setPython(event.target.value)} />
            <small>Only used when you record a run of a Python project. Leave it empty to use the python of your system.</small>
          </label>
        </details>
        </>
      )}
      <p className="add-note">The code is only read. Nothing of it is run and nothing is installed.</p>
      {error && <p className="dock-error" role="alert">{error}</p>}
    </form>
  )
}
