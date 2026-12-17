/** The "Open example" drop-down. */
import { useEffect, useState } from 'react'
import { type ExampleSummary, listExamples } from '../../shared/api/examples'
import { attempt } from '../notify/report'
import { confirmDiscard } from '../store/flowActions'
import { openExample } from './openExample'

export function ExamplesMenu() {
  const [examples, setExamples] = useState<ExampleSummary[]>([])
  // Quiet on page load (the backend banner covers it); loud when the user asks.
  useEffect(() => {
    listExamples().then(setExamples, () => undefined)
  }, [])
  const refresh = () => {
    if (examples.length > 0) return
    void attempt('Listing the examples', async () => setExamples(await listExamples()))
  }

  const open = (name: string) => {
    if (name && confirmDiscard()) void attempt('Opening the example', () => openExample(name))
  }
  return (
    <select aria-label="Open example" value="" onFocus={refresh} onChange={(e) => open(e.target.value)}>
      <option value="">Open example…</option>
      {examples.map((example) => (
        <option key={example.name} value={example.name} title={example.description}>
          {example.title}
          {example.mode === 'map' ? ' (map, view only)' : ''}
        </option>
      ))}
    </select>
  )
}
