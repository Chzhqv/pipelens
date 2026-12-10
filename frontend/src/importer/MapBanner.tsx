/** Shown above an imported map: what it is, what is uncertain, "Make runnable", Walkthrough and "Record a run". */
import { useEffect } from 'react'
import { RecordButton } from '../recording/RecordDialog'
import { useFlowStore } from '../store/flowStore'
import { useTourStore } from '../tour/tourStore'
import { projectName, useImportStore } from './importStore'
import { recordableLanguages } from './languages'
import { MakeRunnable } from './MakeRunnable'

export const BEST_GUESS_TEXT =
  "This map is a best guess. Code can call things in ways parsing cannot see (dynamic calls, reflection, macros), so some calls may be missing or wrong. Dashed edges are uncertain. Arrows mean 'calls', not data."

export const NO_ENTRY_TEXT = 'No entry points found — showing all public functions'

/** Opens the walkthrough bar; pressed again, closes it. */
function WalkthroughButton({ importId }: { importId: string }) {
  const open = useTourStore((s) => s.open && s.importId === importId)
  return (
    <button
      type="button"
      aria-pressed={open}
      onClick={() => (open ? useTourStore.getState().close() : void useTourStore.getState().openBar(importId))}
    >
      Walkthrough
    </button>
  )
}

export function MapBanner() {
  const doc = useFlowStore((s) => s.doc)
  const importId = doc.meta?.import_id
  const view = useImportStore((s) => (importId ? s.views[importId] : undefined))
  const isMap = doc.meta?.mode === 'map'
  const recordable = recordableLanguages(view)

  useEffect(() => {
    if (importId) void useImportStore.getState().fetchMissing(importId)
  }, [importId])

  if (!isMap) return null
  return (
    <div className="banner" role="note">
      <p>{BEST_GUESS_TEXT}</p>
      {view?.no_entry_points && <p>{NO_ENTRY_TEXT}</p>}
      {view && view.warnings.length > 0 && (
        <details>
          <summary>{view.warnings.length} warning(s)</summary>
          <ul>
            {view.warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </details>
      )}
      {importId && <MakeRunnable importId={importId} project={view ? projectName(view.source) : doc.name} />}
      {importId && <WalkthroughButton importId={importId} />}
      {importId && recordable.length > 0 && <RecordButton importId={importId} languages={recordable} bins={view?.rust_bins ?? []} />}
    </div>
  )
}
