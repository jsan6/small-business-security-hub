import { useEffect, useId, useRef, useState } from 'react'
import { X } from 'lucide-react'

import { SETUP_GUIDES } from '../data/setupGuides'
import { useWorkspace } from '../workspace'

/** "Set it up safely": five short steps for something new. */
export default function SetupGuide({ guide, name, done = [], onTick, onClose }: {
  /** One of SETUP_GUIDES, or null to ask what it is. */
  guide: string | null
  /** What it's called, if that's known. */
  name?: string
  /** Steps that are done already on the Network page. */
  done?: string[]
  /** Save a step there. Without it, the ticks only keep your place. */
  onTick?: (key: string, done: boolean) => void
  onClose: () => void
}) {
  const { named } = useWorkspace()
  const dialog = useRef<HTMLDialogElement>(null)
  const [chosen, setChosen] = useState(guide)
  const [ticked, setTicked] = useState<Record<string, boolean>>({})
  const headingId = useId()
  const kindId = useId()
  const steps = chosen ? SETUP_GUIDES[chosen].steps : []
  const isDone = (title: string, key?: string) => ticked[title] ?? Boolean(key && done.includes(key))
  const count = steps.filter((step) => isDone(step.title, step.key)).length

  useEffect(() => {
    const shown = dialog.current
    const before = document.activeElement
    if (shown && !shown.open) shown.showModal()
    return () => {
      shown?.close()
      if (before instanceof HTMLElement && before.isConnected) before.focus()
    }
  }, [])

  return (
    <dialog
      ref={dialog}
      aria-labelledby={headingId}
      // Not onClose: the browser tells that a moment later, when the next guide may already be open.
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-xl overflow-y-auto card p-5 text-ink wrap-anywhere backdrop:bg-black/70"
    >
      <div className="flex items-start justify-between gap-3">
        <h2 id={headingId} className="text-lg font-semibold text-ink">Set {name ? `up ${name}` : 'it up'} safely</h2>
        <button type="button" onClick={onClose} aria-label="Close" className="-m-1 rounded-lg p-2 text-quiet hover:bg-raised"><X size={18} aria-hidden="true" /></button>
      </div>
      <label htmlFor={kindId} className="mt-4 block text-sm font-medium">What is it?</label>
      <select
        id={kindId}
        value={chosen ?? ''}
        onChange={(event) => {
          setChosen(event.target.value)
          setTicked({})
        }}
        className="mt-1 w-full field px-3 py-2 text-sm text-ink"
      >
        <option value="" disabled>Choose</option>
        {Object.entries(SETUP_GUIDES).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
      </select>
      {chosen && (
        <>
          <p role="status" className="mt-4 text-sm font-medium text-ink">
            {count === steps.length ? 'All done. That’s a good start for it.' : `${count} of ${steps.length} done. About 5 minutes.`}
          </p>
          <ul className="mt-2 divide-y divide-line rounded-lg border border-line">
            {steps.map((step) => (
              <li key={step.title}>
                <label className="flex cursor-pointer items-start gap-3 p-3">
                  <input
                    type="checkbox"
                    checked={isDone(step.title, step.key)}
                    onChange={(event) => {
                      setTicked({ ...ticked, [step.title]: event.target.checked })
                      if (step.key) onTick?.(step.key, event.target.checked)
                    }}
                    className="mt-0.5 h-5 w-5 shrink-0 accent-accent"
                  />
                  <span className="min-w-0 text-sm leading-6">
                    <span className="block font-medium text-ink">{named(step.title)}</span>
                    <span className="text-body">{step.how}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs leading-5 text-quiet">
            You do these on the device or in its app. {onTick ? 'Steps that are also under “Protect it” are saved there. The other ticks only keep your place.' : 'The ticks only keep your place while this is open. They aren’t saved.'}
          </p>
        </>
      )}
      <button type="button" onClick={onClose} className="btn btn-quiet mt-4">Close</button>
    </dialog>
  )
}
