/** The application: home, or one open project. Keeps the address bar and the open project in step. */
import { useEffect } from 'react'
import { findTarget, nameTarget } from '../model/names'
import { useRun } from '../model/run'
import { useWorkspace } from '../model/workspace'
import { readRoute, writeRoute } from './route'
// The basic styles come first, so that a feature's own styles win over them.
import '../ui/tokens.css'
import '../ui/ui.css'
import { Home } from '../features/home/Home'
import { Workspace } from './Workspace'
import './app.css'

function useAddress() {
  useEffect(() => {
    let following = false
    const write = (how: 'pushState' | 'replaceState') => {
      const { importId, graph, view, target } = useWorkspace.getState()
      const hash = graph ? writeRoute({ importId, view, at: nameTarget(graph, target) }) : location.hash
      if (hash !== location.hash) history[how](null, '', hash)
    }
    const follow = () => {
      const route = readRoute(location.hash)
      const { importId, graph, open, close, show, look } = useWorkspace.getState()
      following = true // the address leads: writing it now would put a new page over the one gone back to
      show(route.view)
      if (route.importId !== importId) {
        useRun.getState().reset()
        if (route.importId) void open(route.importId)
        else close()
      } else if (graph) look(findTarget(graph, route.at))
      following = false
    }
    follow()
    window.addEventListener('hashchange', follow)
    const unsubscribe = useWorkspace.subscribe((now, before) => {
      if (!now.graph) return
      if (now.graph !== before.graph) {
        void useRun.getState().loadLists()
        if (!before.graph) now.look(findTarget(now.graph, readRoute(location.hash).at)) // just opened
        write('replaceState')
      } else if (!following && (now.target !== before.target || now.view !== before.view)) {
        // Another view is a new page for the back button; another function is not.
        write(now.view === before.view ? 'replaceState' : 'pushState')
      }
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
  const project = useWorkspace((s) => s.graph?.project)
  useEffect(() => {
    document.title = project ? `${project} · pipelens` : 'pipelens'
  }, [project])
  return <div className="pl app">{importId ? <Workspace /> : <Home />}</div>
}
