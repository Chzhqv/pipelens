/** One open project: explorer, stage, inspector, and the run dock below the stage. */
import { lazy, Suspense, useMemo, useState } from 'react'
import { Explorer } from '../features/explorer/Explorer'
import { Inspector } from '../features/inspector/Inspector'
import { RunDock } from '../features/run/RunDock'
import { useRun } from '../model/run'
import { useWorkspace, type View } from '../model/workspace'
import { SearchDialog } from '../features/search/SearchDialog'
import { Button, IconButton } from '../ui/Button'
import { Guard } from '../ui/Guard'
import { useKeys, useNoPageZoom, useRemembered } from '../ui/hooks'
import { Resizer } from '../ui/Resizer'
import { Segments } from '../ui/Segments'
import type { IconName } from '../ui/Icon'
import { HelpDialog } from './HelpDialog'
import { shortcuts, taskCommands } from './shortcuts'

const STAGES: Record<View, ReturnType<typeof lazy>> = {
  map: lazy(() => import('../features/map/MapView')),
  diagram: lazy(() => import('../features/diagram/DiagramView')),
  overview: lazy(() => import('../features/overview/OverviewView')),
}

const Windows = lazy(() => import('../features/windows/Windows'))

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
  const [dialog, setDialog] = useState<'search' | 'help' | null>(null)
  const list = useMemo(() => shortcuts({ search: () => setDialog('search'), help: () => setDialog('help') }), [])
  useKeys(Object.fromEntries([...list, { ...list[0], key: '/' }].filter((s) => s.key).map((s) => [s.key, s.act])))
  const Stage = STAGES[view]
  const stage = useNoPageZoom(view !== 'overview')
  return (
    <div className="workspace" style={{ gridTemplateColumns: `minmax(0, ${left}px) 5px minmax(320px, 1fr) 5px minmax(0, ${right}px)` }}>
      <header className="topbar">
        <a className="topbar-home" href="#/" title="All projects">pipelens</a>
        <span className="topbar-project">{graph?.project}</span>
        <Segments label="View" value={view} options={TABS} onChange={show} />
        <div className="topbar-end">
          <Button icon="search" className="topbar-search" onClick={() => setDialog('search')}>Search <kbd className="kbd">Ctrl K</kbd></Button>
          <IconButton icon="more" name="Keyboard shortcuts" keys="?" onClick={() => setDialog('help')} />
        </div>
      </header>
      {graph ? <Guard area="The list of files"><Explorer key={graph.importId} /></Guard> : <div />}
      <Resizer name="Width of the explorer" kind="column" size={left} min={190} max={480} direction={1} onSize={setLeft} />
      <div className="middle" style={{ gridTemplateRows: running ? `minmax(120px, 1fr) 5px ${low}px` : 'minmax(0, 1fr) auto' }}>
      <main ref={stage} className="stage" aria-label="Stage" aria-busy={status === 'loading'}>
        {status === 'loading' && <p className="stage-note" role="status">Opening the project…</p>}
        {status === 'failed' && <div className="stage-note" role="alert"><p>{error}</p><a className="button is-solid" href="#/">All projects</a></div>}
        {graph && <Guard key={`${graph.importId} ${view}`} area="This view"><Suspense fallback={null}><Stage /></Suspense></Guard>}
        {graph && view !== 'overview' && <Guard key={`${graph.importId} windows`} area="The windows"><Suspense fallback={null}><Windows /></Suspense></Guard>}
      </main>
      {running && <Resizer name="Height of the run" kind="row" size={low} min={130} max={520} direction={-1} onSize={setLow} />}
      {graph && <Guard area="The run"><RunDock /></Guard>}
      </div>
      <Resizer name="Width of the details" kind="column" size={right} min={260} max={720} direction={-1} onSize={setRight} />
      {graph ? <Guard area="The details"><Inspector /></Guard> : <div />}
      {dialog === 'search' && <SearchDialog commands={[...list, ...taskCommands()]} onClose={() => setDialog(null)} />}
      {dialog === 'help' && <HelpDialog list={list} onClose={() => setDialog(null)} />}
    </div>
  )
}
