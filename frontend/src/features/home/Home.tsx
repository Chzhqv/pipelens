/** The first screen: the projects, and one field to add another. */
import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../../shared/api/client'
import { type ImportSummary, listImports } from '../../shared/api/graph'
import { ago, languageName, plural } from '../../shared/format'
import { Button } from '../../ui/Button'
import { AddProject } from './AddProject'
import './home.css'

const RUNNING = ['pending', 'parsing', 'naming']

function Project({ item, onAgain }: { item: ImportSummary; onAgain: (source: string) => void }) {
  const facts = [
    item.functions > 0 && plural(item.functions, 'function'), item.files > 0 && plural(item.files, 'file'),
    item.languages.map(languageName).join(', '), item.recordings > 0 && plural(item.recordings, 'recording'),
  ].filter(Boolean).join(' · ')
  const body = (
    <>
      <strong>{item.name}</strong>
      <span>{item.status === 'failed' ? (item.error ?? 'It could not be read.') : RUNNING.includes(item.status) ? 'Still being read…' : item.has_graph ? facts : 'Imported before the map existed. Import it again to see it.'}</span>
      <small title={item.source}>{item.source}</small>
      <time dateTime={item.created_at ?? undefined}>{ago(item.created_at)}</time>
    </>
  )
  return (
    <li className={item.has_graph ? undefined : 'is-off'}>
      {item.has_graph ? <a href={`#/${item.id}/map`}>{body}</a> : <div>{body}</div>}
      {!item.has_graph && !RUNNING.includes(item.status) && <Button look="solid" onClick={() => onAgain(item.source)}>Import again</Button>}
    </li>
  )
}

export function Home() {
  const [projects, setProjects] = useState<ImportSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [again, setAgain] = useState('')
  const load = useCallback(() => {
    listImports().then((list) => {
      setProjects(list)
      setError(null)
    }, (problem) => setError(problem instanceof ApiError && problem.status > 0 ? `The server answered ${problem.status}.` : 'The pipelens server does not answer. Is it running?'))
  }, [])
  useEffect(load, [load])
  // An import goes on when the page is left or loaded again: ask until it has ended.
  useEffect(() => {
    if (!projects?.some((p) => RUNNING.includes(p.status))) return
    const timer = setTimeout(load, 1500)
    return () => clearTimeout(timer)
  }, [projects, load])

  // One project can be imported many times: show the newest of each source, the older ones on request.
  const [all, setAll] = useState(false)
  const newest = projects?.filter((p, i) => projects.findIndex((q) => q.source === p.source) === i) ?? []
  const shown = all ? (projects ?? []) : newest
  return (
    <main className="home">
      <header>
        <h1>pipelens</h1>
        <p>See how a codebase is built, and watch a call travel through it.</p>
      </header>
      <AddProject key={again} initial={again} onChange={load} />
      {error && <p className="dock-error" role="alert">{error}</p>}
      {shown.length > 0 && (
        <section aria-label="Projects">
          <h2>Projects</h2>
          <ul>{shown.map((item) => <Project key={item.id} item={item} onAgain={(source) => { setAgain(source); window.scrollTo?.(0, 0) }} />)}</ul>
          {projects && projects.length > newest.length && <Button onClick={() => setAll(!all)}>{all ? 'Show only the newest of each' : `Show ${plural(projects.length - newest.length, 'older import')}`}</Button>}
        </section>
      )}
      {projects?.length === 0 && <p className="home-none">No projects yet. Type a folder on this computer or a git address above.</p>}
    </main>
  )
}
