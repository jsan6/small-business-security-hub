import { useState, type ReactNode } from 'react'
import { CheckCircle2 } from 'lucide-react'

import { changeDevice, type NetworkDevice } from '../../services/network'
import { focusSoon, primaryButton, secondaryButton, type Actions } from './ui'

export interface Step {
  key: string
  title: string
  why: string
  body: ReactNode
}

/** Steps for one device: the next one is open, and each can be marked as done. */
export default function Steps({ device, steps, actions, headingId }: {
  device: NetworkDevice
  steps: Step[]
  actions: Actions
  /** Where the keyboard goes after a step. */
  headingId: string
}) {
  const next = steps.find((step) => !device.steps.includes(step.key))?.key
  const [open, setOpen] = useState<string | null>(null)
  const shown = open ?? next

  async function mark(step: string, done: boolean) {
    const page = await actions.change(() => changeDevice(device.id, { steps: { [step]: done } }), 'That couldn’t be saved. Try again.')
    if (page) {
      setOpen(null)
      focusSoon(headingId)
    }
  }

  return (
    <ol className="mt-4 space-y-2">
      {steps.map(({ key, title, why, body }, index) => {
        const done = device.steps.includes(key)
        return (
          <li key={key} className="rounded-lg border border-slate-800 p-3">
            <button
              type="button"
              aria-expanded={shown === key}
              onClick={() => setOpen(shown === key ? '' : key)}
              className="flex w-full items-center gap-3 text-left text-sm font-medium text-white"
            >
              {done
                ? <CheckCircle2 size={20} className="shrink-0 text-emerald-400" aria-label="Done" />
                : <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-slate-500 text-xs">{index + 1}</span>}
              {title}
            </button>
            {shown === key && (
              <div className="mt-2 pl-8">
                <p className="text-sm leading-6 text-slate-300">{why}</p>
                {body}
                <button type="button" onClick={() => void mark(key, !done)} className={`mt-3 ${done ? secondaryButton : primaryButton}`}>
                  {done ? 'Not done after all' : 'I’ve done this'}
                </button>
              </div>
            )}
          </li>
        )
      })}
    </ol>
  )
}
