/**
 * In the tour bar: what is shown, the guess or one of the saved recordings of this import,
 * each with Delete (asked once).
 */
import { useEffect, useState } from 'react'
import { sourceLabel } from '../tour/player'
import { useTourStore } from '../tour/tourStore'
import { recordableLanguages } from '../importer/languages'
import { useImportStore } from '../importer/importStore'
import { describeRecording, isPlayable, useRecordingStore } from './recordingStore'
import { isActive, type Recording } from './types'

/** One empty list, so the selector below gives the same value each time (React asks for that). */
const NONE: Recording[] = []

export function RecordingList({ importId }: { importId: string }) {
  const list = useRecordingStore((s) => (s.importId === importId ? s.list : NONE))
  const recordingId = useTourStore((s) => s.recordingId)
  // With more than one recordable language each row says which one it ran.
  const withLanguage = useImportStore((s) => recordableLanguages(s.views[importId]).length > 1)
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
            const text = describeRecording(recording, withLanguage)
            return (
              <li key={recording.id}>
                <button
                  type="button"
                  aria-pressed={recordingId === recording.id}
                  disabled={!isPlayable(recording)}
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
                    disabled={isActive(recording.status)}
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
