import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from 'react'

import { FormError } from './auth/fields'

/**
 * A form over the page. The browser's own dialog does the hard parts: the page
 * behind can't be reached by keyboard or screen reader, and Escape closes it.
 * It's named after the first h2 inside, and focus goes back where it was.
 */
export default function Modal({ onClose, error = '', children }: { onClose: () => void; error?: string; children: ReactNode }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const id = useId()

  // Before anything is drawn, and before what opens next takes the focus.
  useLayoutEffect(() => {
    const dialog = dialogRef.current
    const before = document.activeElement
    const heading = dialog?.querySelector('h2')
    if (heading) heading.id ||= id
    if (dialog && !dialog.open) dialog.showModal()
    // On the form itself, not a field: its name is read out, and no phone keyboard covers it.
    dialog?.focus()
    return () => {
      dialog?.close()
      if (before instanceof HTMLElement && before.isConnected) before.focus()
    }
  }, [id])

  // Saving starts from the bottom of the form, so go up to where the problem is told.
  useEffect(() => {
    if (error) dialogRef.current?.scrollTo({ top: 0 })
  }, [error])

  return (
    <dialog
      ref={dialogRef}
      tabIndex={-1}
      aria-labelledby={id}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="m-auto max-h-[calc(100dvh-2rem)] w-[min(42rem,calc(100vw-2rem))] overflow-y-auto rounded-2xl border border-slate-700 bg-slate-900 p-0 text-slate-100 shadow-2xl outline-none backdrop:bg-black/70 backdrop:backdrop-blur-sm"
    >
      {error && <div className="p-5 pb-0"><FormError message={error} /></div>}
      {children}
    </dialog>
  )
}
