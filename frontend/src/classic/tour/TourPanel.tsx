/**
 * In the side panel while a walkthrough is open: the stop's text, where we are, badges, and the
 * fixed note. For a recorded run also the real duration, repeats, the preview, and the calls
 * the map missed.
 */
import { missedReason } from '../recording/overlay'
import type { Overlay } from '../recording/types'
import { badges, breadcrumb, noteFor, stopFacts, stopPreview } from './player'
import { useTourStore } from './tourStore'

/** Turns `name` in a stop's text into code. */
function Text({ text }: { text: string }) {
  return <p className="tour-text">{text.split(/(`[^`]+`)/).map((part, i) => (part.startsWith('`') && part.endsWith('`') && part.length > 1 ? <code key={i}>{part.slice(1, -1)}</code> : part))}</p>
}

/** Every recorded call the map has no arrow or no box for. */
function MissedList({ overlay }: { overlay: Overlay }) {
  return (
    <section aria-label="Calls the map missed" className="tour-missed">
      <h3>Calls the map missed</h3>
      {overlay.missed.length === 0 ? (
        <p className="hint">None: every recorded call is on the map.</p>
      ) : (
        <ul>
          {overlay.missed.map((missed, index) => (
            <li key={index}>
              <code>{missed.caller_name}</code> → <code>{missed.callee_name}</code>
              {missed.count > 1 && ` (${missed.count} times)`}: {missedReason(missed)}{' '}
              <span className="hint">
                {missed.file}:{missed.line}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function TourPanel() {
  const open = useTourStore((s) => s.open)
  const tour = useTourStore((s) => s.tour)
  const at = useTourStore((s) => s.at)
  const recorded = useTourStore((s) => s.recordingId !== null)
  const overlay = useTourStore((s) => s.overlay)
  if (!open) return null
  const stop = tour?.stops[at]
  const facts = stop ? stopFacts(stop) : []
  const preview = stop ? stopPreview(stop) : null
  return (
    <section aria-label="Walkthrough" className="tour-panel">
      <h2>Walkthrough</h2>
      <p className={recorded ? 'tour-note tour-note-trace' : 'tour-note'}>{noteFor(recorded)}</p>
      {!tour && !recorded && <p className="hint">Pick a start point above the map.</p>}
      {!tour && recorded && <p className="hint">Loading the recording…</p>}
      {tour && !stop && <p className="hint">{recorded ? 'This recording has no calls of functions on the map.' : 'This function calls nothing the importer could find.'}</p>}
      {tour && stop && (
        <>
          <nav aria-label="Call stack" className="tour-crumbs">
            {breadcrumb(tour, at).join(' › ')}
          </nav>
          <div className="tour-badges">
            {badges(stop).map((badge) => (
              <span key={badge} className="tour-badge">
                {badge}
              </span>
            ))}
          </div>
          <Text text={stop.text} />
          {facts.length > 0 && <p className="tour-facts">{facts.join(' · ')}</p>}
          {preview && (
            <pre className="tour-preview" aria-label="Preview of values">
              {preview}
            </pre>
          )}
        </>
      )}
      {overlay && <MissedList overlay={overlay} />}
    </section>
  )
}
