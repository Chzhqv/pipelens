/** The application: home, or one open project. Keeps the address bar and the open project in step. */
import { useEffect } from 'react'
import '../ui/tokens.css'
import '../ui/ui.css'
import { findTarget, nameTarget } from '../model/names'
import { useRun } from '../model/run'
import { useWorkspace } from '../model/workspace'
import { readRoute, writeRoute } from './route'
import { Home } from '../features/home/Home'
import { Workspace } from './Workspace'
import './app.css'

function useAddress() {
  useEffect(() => {
    let wanted = ''
    const follow = () => {
      const route = readRoute(location.hash)
      const { importId, graph, open, close, show, look } = useWorkspace.getState()
      show(route.view)
      if (!route.importId) return importId && close()
      if (route.importId !== importId) {
        wanted = route.at
        useRun.getState().reset()
        void open(route.importId)
      } else if (graph) look(findTarget(graph, route.at))
    }
    follow()
    window.addEventListener('hashchange', follow)
    const unsubscribe = useWorkspace.subscribe((now, before) => {
      if (now.graph && now.graph !== before.graph) {
        void useRun.getState().loadLists()
        const first = wanted
        wanted = ''
        if (first) return now.look(findTarget(now.graph, first))
        // No return: an edit of the parts can also move what we look at, when its part is hidden.
      }
      if (!now.graph || (now.target === before.target && now.view === before.view)) return
      const hash = writeRoute({ importId: now.importId, view: now.view, at: nameTarget(now.graph, now.target) })
      // Another view is a new page for the back button; another function is not.
      if (hash !== location.hash) history[now.view === before.view ? 'replaceState' : 'pushState'](null, '', hash)
    })
    return () => {
      window.removeEventListener('hashchange', follow)
      unsubscribe()
    }
  }, [])
}

export default function App() {
  useAddress()
  const importId = useWorkspace((s) => s.importId)
  return <div className="pl app">{importId ? <Workspace /> : <Home />}</div>
}
