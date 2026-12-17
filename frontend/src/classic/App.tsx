/** Page layout: toolbar on top, palette, canvas and sidebar below. */
import { ReactFlowProvider } from '@xyflow/react'
import { useEffect } from 'react'
import './App.css'
import { BackendBanner } from './backend/BackendBanner'
import { useBackendStore } from './backend/backendStore'
import { Canvas } from './canvas/Canvas'
import { Palette } from './canvas/Palette'
import { ImportDialog } from './importer/ImportDialog'
import { MapBanner } from './importer/MapBanner'
import { SourcePanel } from './importer/SourcePanel'
import { attempt } from './notify/report'
import { Toasts } from './notify/Toasts'
import { ProblemsPanel } from './panels/ProblemsPanel'
import { SettingsPanel } from './panels/SettingsPanel'
import { Toolbar } from './panels/Toolbar'
import { RunPanel } from './run/RunPanel'
import { useRunStore } from './run/runStore'
import { reopenLastFlow } from './store/flowActions'
import { useFlowStore } from './store/flowStore'
import { useUiStore } from './store/uiStore'
import { TourBar } from './tour/TourBar'
import { TourPanel } from './tour/TourPanel'
import { useShortcuts } from './useShortcuts'
import { useUnloadWarning } from './useUnloadWarning'

/** On page load: see that the backend is there, then reopen the last flow. */
async function startUp() {
  if (await useBackendStore.getState().check()) await attempt('Opening your last flow', reopenLastFlow)
}

export default function App() {
  const readOnly = useFlowStore((s) => s.doc.meta?.mode === 'map')
  const flowId = useFlowStore((s) => s.doc.id)
  const importOpen = useUiStore((s) => s.importOpen)
  const closeImport = useUiStore((s) => s.closeImport)
  useShortcuts()
  useUnloadWarning()

  useEffect(() => void startUp(), [])
  // If this flow was running when the page was closed, follow that run again.
  useEffect(() => useRunStore.getState().resume(flowId), [flowId])

  return (
    <ReactFlowProvider>
      <div className="app">
        <Toolbar />
        <BackendBanner />
        <Palette disabled={readOnly} />
        <div className="center">
          <MapBanner />
          <TourBar />
          <Canvas readOnly={readOnly} />
        </div>
        <aside className="sidebar">
          {!readOnly && <SettingsPanel />}
          <ProblemsPanel />
          <RunPanel />
          <TourPanel />
          <SourcePanel />
        </aside>
      </div>
      {importOpen && <ImportDialog onClose={closeImport} />}
      <Toasts />
    </ReactFlowProvider>
  )
}
