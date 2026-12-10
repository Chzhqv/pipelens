/**
 * In the tour bar: what is shown, the guess or one of the saved recordings of this import,
 * each with Delete (asked once).
 */
import { useEffect, useState } from 'react'
import { sourceLabel } from '../tour/player'
import { useTourStore } from '../tour/tourStore'
import { describeRecording, useRecordingStore } from './recordingStore'

export function RecordingList({ importId }: { importId: string }) {
  const list = useRecordingStore((s) => (s.importId === importId ? s.list : []))
  const recordingId = useTourStore((s) => s.recordingId)
  const [open, setOpen] = useState(false)
  const [confirming, setConfirming] = useState<string | null>(null)

  useEffect(() => {
    void useRecordingStore.getState().load(importId)
  }, [importId])

  const pick = (choose: () => void) => {
    choose()
    setOpen(false)
    setConfirming(null)
  }

  return (
    <div className="tour-sources">
      <button type="button" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}>
        Show: {sourceLabel(recordingId !== null)} ▾
      </button>
      {open && (
        <ul aria-label="What to show" className="tour-source-list">
          <li>
            <button type="button" aria-pressed={recordingId === null} onClick={() => pick(useTourStore.getState().chooseGuess)}>
              Guess from reading the code
            </button>
          </li>
          {list.length === 0 && <li className="hint">No recordings yet. Use “Record a run” above.</li>}
          {list.map((recording) => {
            const text = describeRecording(recording)
            return (
              <li key={recording.id}>
                <button
                  type="button"
                  aria-pressed={recordingId === recording.id}
                  disabled={recording.status === 'running' || recording.event_count === 0}
                  title={recording.note ?? undefined}
                  onClick={() => pick(() => void useTourStore.getState().chooseRecording(recording.id))}
                >
                  {text}
                </button>
                {confirming === recording.id ? (
                  <span role="group" aria-label="Confirm delete">
                    Delete this recording?{' '}
                    <button
                      type="button"
                      onClick={() => {
                        setConfirming(null)
                        void useRecordingStore.getState().remove(importId, recording.id)
                      }}
                    >
                      Yes, delete
                    </button>
                    <button type="button" onClick={() => setConfirming(null)}>
                      Keep
                    </button>
                  </span>
                ) : (
                  <button
                    type="button"
                    aria-label={`Delete ${text}`}
                    disabled={recording.status === 'running'}
                    onClick={() => setConfirming(recording.id)}
                  >
                    Delete
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
