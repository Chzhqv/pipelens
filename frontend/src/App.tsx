import { useEffect, useState } from 'react'
import { getHealth } from './api/client'
import './App.css'

type BackendState = 'checking' | 'ok' | 'down'

export default function App() {
  const [backend, setBackend] = useState<BackendState>('checking')

  useEffect(() => {
    let alive = true
    getHealth()
      .then((h) => alive && setBackend(h.status === 'ok' ? 'ok' : 'down'))
      .catch(() => alive && setBackend('down'))
    return () => {
      alive = false
    }
  }, [])

  return (
    <main className="app">
      <h1>
        pipelens · <span data-testid="backend-status" className={`status status-${backend}`}>backend {backend}</span>
      </h1>
      <p>Canvas comes in M4.</p>
    </main>
  )
}
