import { useId, useLayoutEffect, useRef, type ReactNode } from 'react'
import { CheckCircle2, ChevronDown } from 'lucide-react'

/** One device where everything passes, as one line: what passed, and how old that is. Opens to all of it. */
export function PassingDevice({ icon, name, what, when, closed, onOpen }: {
  icon: ReactNode
  name: string
  /** "All 12 checks passed". */
  what: string
  /** "Last report 3 hours ago". */
  when: string
  /** It was open just now, so the keyboard comes back here. */
  closed: boolean
  onOpen: () => void
}) {
  const button = useRef<HTMLButtonElement>(null)
  const about = useId()
  useLayoutEffect(() => {
    if (closed) button.current?.focus()
  }, [closed])
  return (
    <li className="relative flex min-h-11 items-center gap-3 card px-5 py-3 hover:bg-raised xl:col-span-2">
      {icon}
      <div className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3">
        <h3 className="min-w-0 font-semibold text-ink">
          {/* The whole line can be clicked. */}
          <button ref={button} type="button" aria-expanded={false} aria-describedby={about} onClick={onOpen} className="break-words text-left after:absolute after:inset-0 after:rounded-xl">
            {name}
          </button>
        </h3>
        <p id={about} className="flex flex-wrap gap-x-3 text-sm text-quiet">
          <span className="inline-flex items-center gap-1.5 text-body">
            <CheckCircle2 size={14} className="shrink-0 text-good" aria-hidden="true" /> {what}
          </span>
          <span>{when}</span>
        </p>
      </div>
      <ChevronDown size={17} className="shrink-0 text-quiet" aria-hidden="true" />
    </li>
  )
}

/** Back to one line. It takes the keyboard when the device was just opened: the line that was clicked is gone. */
export function BackToOneLine({ name, onClose }: { name: string; onClose: () => void }) {
  const button = useRef<HTMLButtonElement>(null)
  useLayoutEffect(() => button.current?.focus(), [])
  return (
    <button ref={button} type="button" aria-expanded aria-label={`Show less about ${name}`} onClick={onClose} className="mb-3 inline-flex items-center sm:pointer-fine:min-h-6 gap-1 text-sm font-medium text-link hover:underline">
      <ChevronDown size={15} className="rotate-180" aria-hidden="true" /> Show less
    </button>
  )
}
