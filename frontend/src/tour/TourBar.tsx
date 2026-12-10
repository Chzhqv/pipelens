/** Under the map banner while a walkthrough is open: what is shown, start point, play controls, speed, follow. */
import { RecordingList } from '../recording/RecordingList'
import { useTourStore } from './tourStore'
import { sourceLabel, SPEEDS, type Speed } from './player'
import type { TourStart } from './types'

function StartPicker() {
  const starts = useTourStore((s) => s.starts)
  const chosen = useTourStore((s) => s.tour?.start ?? '')
  const loading = useTourStore((s) => s.loading)
  const choose = useTourStore((s) => s.choose)
  // Entry points first, then any other function (plan Q4).
  const entries = starts?.filter((s) => s.reasons.length > 0) ?? []
  const others = starts?.filter((s) => s.reasons.length === 0) ?? []
  const option = (start: TourStart) => (
    <option key={start.function} value={start.function} title={start.reasons.join(', ')}>
      {start.label}
    </option>
  )
  return (
    <label>
      Start at{' '}
      <select value={chosen} disabled={!starts || loading} onChange={(e) => e.target.value && void choose(e.target.value)}>
        <option value="">{starts ? 'Pick a start point…' : 'Loading…'}</option>
        {entries.length > 0 && <optgroup label="Entry points">{entries.map(option)}</optgroup>}
        {others.length > 0 && <optgroup label="Other functions">{others.map(option)}</optgroup>}
      </select>
    </label>
  )
}

function Controls() {
  const tour = useTourStore((s) => s.tour)
  const at = useTourStore((s) => s.at)
  const playing = useTourStore((s) => s.playing)
  const speed = useTourStore((s) => s.speed)
  const follow = useTourStore((s) => s.follow)
  const actions = useTourStore.getState()
  if (!tour || tour.stops.length === 0) return null
  const total = tour.stops.length
  return (
    <>
      <button type="button" onClick={actions.toggle} className="tour-play">
        {playing ? 'Pause' : 'Play'}
      </button>
      <button type="button" onClick={actions.back} disabled={at === 0}>
        Back
      </button>
      <button type="button" onClick={actions.next} disabled={at === total - 1}>
        Next
      </button>
      <button type="button" onClick={actions.restart}>
        Restart
      </button>
      <label>
        Speed{' '}
        <select value={speed} onChange={(e) => actions.setSpeed(Number(e.target.value) as Speed)}>
          {SPEEDS.map((value) => (
            <option key={value} value={value}>
              {value}×
            </option>
          ))}
        </select>
      </label>
      <input
        type="range"
        aria-label="Stop"
        min={1}
        max={total}
        value={at + 1}
        onChange={(e) => actions.jump(Number(e.target.value))}
      />
      <span className="tour-count">
        {at + 1} / {total}
      </span>
      <label>
        <input type="checkbox" checked={follow} onChange={(e) => actions.setFollow(e.target.checked)} /> Follow
      </label>
    </>
  )
}

/** "Guess" or "Recorded run", each in its own colour. */
function SourceLabel({ recorded }: { recorded: boolean }) {
  return <span className={`tour-source ${recorded ? 'tour-source-trace' : 'tour-source-guess'}`}>{sourceLabel(recorded)}</span>
}

export function TourBar() {
  const open = useTourStore((s) => s.open)
  const cut = useTourStore((s) => s.tour?.cut)
  const close = useTourStore((s) => s.close)
  const importId = useTourStore((s) => s.importId)
  const recorded = useTourStore((s) => s.recordingId !== null)
  if (!open) return null
  return (
    <div className={`tour-bar${recorded ? ' tour-bar-trace' : ''}`} role="toolbar" aria-label="Walkthrough">
      <SourceLabel recorded={recorded} />
      {importId && <RecordingList importId={importId} />}
      {!recorded && <StartPicker />}
      <Controls />
      <span className="spacer" />
      <button type="button" onClick={close}>
        Close
      </button>
      {cut && <p className="tour-cut">Shortened: {cut}</p>}
    </div>
  )
}
