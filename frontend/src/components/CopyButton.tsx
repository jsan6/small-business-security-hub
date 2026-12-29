import { useEffect, useRef, useState } from 'react'
import { Copy } from 'lucide-react'
import { COPY_FAILED_MESSAGE, copyOrSelect } from '../utils/copy'

const SHOW_COPIED_MS = 3000

/**
 * The one Copy button for the whole app (see utils/copy.ts).
 *
 * Always says what happened: "Copied" for a few seconds, or, when the
 * browser won't copy (a plain http:// address on a phone), it shows the
 * text selected underneath with how to copy it by hand. Never nothing.
 */
export default function CopyButton({
  text,
  label = 'Copy',
  className = 'inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-600 px-3 py-2 text-sm font-medium text-slate-100 hover:border-cyan-400',
  iconSize = 15,
}: {
  text: string
  label?: string
  className?: string
  iconSize?: number
}) {
  const [copied, setCopied] = useState(false)
  const [failed, setFailed] = useState(false)
  const fallbackRef = useRef<HTMLElement>(null)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => () => window.clearTimeout(timer.current), [])

  async function copy() {
    setFailed(false)
    const { result } = await copyOrSelect(text, null)
    if (result === 'failed') {
      setCopied(false)
      setFailed(true)
      return
    }
    setCopied(true)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setCopied(false), SHOW_COPIED_MS)
  }

  // Once the selectable copy is on screen, select it.
  useEffect(() => {
    if (failed && fallbackRef.current) {
      const selection = document.getSelection()
      const range = document.createRange()
      range.selectNodeContents(fallbackRef.current)
      selection?.removeAllRanges()
      selection?.addRange(range)
    }
  }, [failed])

  return (
    <span className="inline-flex flex-col gap-2">
      <button type="button" onClick={() => void copy()} className={className}>
        <Copy size={iconSize} aria-hidden="true" />
        {copied ? 'Copied' : label}
      </button>
      <span role="status" className="sr-only">{copied ? 'Copied' : ''}</span>
      {failed && (
        <span role="alert" className="block max-w-full text-sm text-amber-100">
          {COPY_FAILED_MESSAGE}
          <code
            ref={fallbackRef}
            tabIndex={0}
            onClick={(event) => {
              const range = document.createRange()
              range.selectNodeContents(event.currentTarget)
              document.getSelection()?.removeAllRanges()
              document.getSelection()?.addRange(range)
            }}
            className="mt-2 block select-all whitespace-pre-wrap break-all rounded-md bg-slate-950 px-3 py-3 font-mono text-base text-white"
          >
            {text}
          </code>
        </span>
      )}
    </span>
  )
}
