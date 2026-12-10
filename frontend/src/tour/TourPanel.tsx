/** In the side panel while a walkthrough is open: the stop's text, where we are, badges, and the fixed note. */
import { badges, breadcrumb, FIXED_NOTE } from './player'
import { useTourStore } from './tourStore'

/** Turns `name` in a stop's text into code. */
function Text({ text }: { text: string }) {
  return <p className="tour-text">{text.split(/(`[^`]+`)/).map((part, i) => (part.startsWith('`') && part.endsWith('`') && part.length > 1 ? <code key={i}>{part.slice(1, -1)}</code> : part))}</p>
}

export function TourPanel() {
  const open = useTourStore((s) => s.open)
  const tour = useTourStore((s) => s.tour)
  const at = useTourStore((s) => s.at)
  if (!open) return null
  const stop = tour?.stops[at]
  return (
    <section aria-label="Walkthrough" className="tour-panel">
      <h2>Walkthrough</h2>
      <p className="tour-note">
        {FIXED_NOTE}
      </p>
      {!tour && <p className="hint">Pick a start point above the map.</p>}
      {tour && !stop && <p className="hint">This function calls nothing the importer could find.</p>}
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
        </>
      )}
    </section>
  )
}
