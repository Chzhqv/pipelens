import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'

// The builder from before the new interface is kept, unchanged, at "/?classic".
const classic = new URLSearchParams(location.search).has('classic')
const App = lazy(() => (classic ? import('./classic/App') : import('./app/App')))

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={null}>
      <App />
    </Suspense>
  </StrictMode>,
)
