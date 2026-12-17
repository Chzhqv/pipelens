/** A dialog on the browser's own element: focus stays inside, Escape closes it, the page behind is inert. */
import { type ReactNode, useEffect, useRef } from 'react'

export function Dialog({ label, className = '', onClose, children }: { label: string; className?: string; onClose: () => void; children: ReactNode }) {
  const box = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const element = box.current!
    if (!element.open) element.showModal?.()
    return () => element.close?.()
  }, [])
  return (
    <dialog ref={box} className={`dialog ${className}`} aria-label={label} onClose={onClose} onClick={(event) => event.target === box.current && onClose()}>
      {children}
    </dialog>
  )
}
