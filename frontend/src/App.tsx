/** Page layout: toolbar on top, palette, canvas and sidebar below. */
import { ReactFlowProvider } from '@xyflow/react'
import { useCallback, useEffect, useState } from 'react'
import './App.css'
import { Canvas } from './canvas/Canvas'
import { Palette } from './canvas/Palette'
import { ProblemsPanel } from './panels/ProblemsPanel'
import { SettingsPanel } from './panels/SettingsPanel'
import { Toolbar } from './panels/Toolbar'
import { errorText, reopenLastFlow } from './store/flowActions'
import { useFlowStore } from './store/flowStore'
import { useShortcuts } from './useShortcuts'

/** Runs async tasks and keeps the last error message for the toolbar. */
function useTasks() {
  const [notice, setNotice] = useState('')
  const run = useCallback((task: () => Promise<unknown>) => {
    setNotice('')
    task().catch((error) => setNotice(errorText(error)))
  }, [])
  return { notice, run }
}

export default function App() {
  const { notice, run } = useTasks()
  const readOnly = useFlowStore((s) => s.doc.meta?.mode === 'map')
  useShortcuts()

  useEffect(() => run(reopenLastFlow), [run])

  return (
    <ReactFlowProvider>
      <div className="app">
        <Toolbar run={run} notice={notice} />
        <Palette disabled={readOnly} />
        <Canvas readOnly={readOnly} />
        <aside className="sidebar">
          {!readOnly && <SettingsPanel />}
          <ProblemsPanel />
        </aside>
      </div>
    </ReactFlowProvider>
  )
}
