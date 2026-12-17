/** One open project: explorer, stage, inspector, and the run dock below the stage. */
import { lazy, Suspense } from 'react'
import { Explorer } from '../features/explorer/Explorer'
import { Inspector } from '../features/inspector/Inspector'
import { RunDock } from '../features/run/RunDock'
import { useRun } from '../model/run'
import { useWorkspace, type View } from '../model/workspace'
import { useRemembered } from '../ui/hooks'
import { Resizer } from '../ui/Resizer'
import { Segments } from '../ui/Segments'
import type { IconName } from '../ui/Icon'

const MapView = lazy(() => import('../features/map/MapView'))

const TABS: Array<{ id: View; name: string; icon: IconName; keys: string }> = [
  { id: 'map', name: 'Map', icon: 'map', keys: '1' },
  { id: 'diagram', name: 'Diagram', icon: 'diagram', keys: '2' },
  { id: 'overview', name: 'Overview', icon: 'overview', keys: '3' },
]

export function Workspace() {
  const { status, error, graph, view, show } = useWorkspace()
  const [left, setLeft] = useRemembered('explorer', 264)
  const [right, setRight] = useRemembered('inspector', 356)
  const [low, setLow] = useRemembered('dock', 196)
  const running = useRun((s) => s.script !== null)
  return (
    <div className="workspace" style={{ gridTemplateColumns: `${left}px 5px minmax(320px, 1fr) 5px ${right}px` }}>
      <header className="topbar">
        <a className="topbar-home" href="#/" title="All projects">pipelens</a>
        <span className="topbar-project">{graph?.project}</span>
        <Segments label="View" value={view} options={TABS} onChange={show} />
        <span />
      </header>
      {graph ? <Explorer key={graph.importId} /> : <div />}
      <Resizer name="Width of the explorer" kind="column" size={left} min={190} max={480} direction={1} onSize={setLeft} />
      <div className="middle" style={{ gridTemplateRows: running ? `minmax(120px, 1fr) 5px ${low}px` : 'minmax(0, 1fr) auto' }}>
      <main className="stage" aria-label="Stage" aria-busy={status === 'loading'}>
        {status === 'loading' && <p className="stage-note" role="status">Opening the project…</p>}
        {status === 'failed' && <div className="stage-note" role="alert"><p>{error}</p><a className="button is-solid" href="#/">All projects</a></div>}
        {graph && <Suspense fallback={null}>{view === 'map' && <MapView />}</Suspense>}
      </main>
      {running && <Resizer name="Height of the run" kind="row" size={low} min={130} max={520} direction={-1} onSize={setLow} />}
      {graph && <RunDock />}
      </div>
      <Resizer name="Width of the details" kind="column" size={right} min={260} max={720} direction={-1} onSize={setRight} />
      {graph ? <Inspector /> : <div />}
    </div>
  )
}
