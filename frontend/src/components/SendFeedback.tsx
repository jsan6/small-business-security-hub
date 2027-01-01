import { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { CheckCircle2, MessageSquare, X } from 'lucide-react'

import { apiErrorMessage, FEEDBACK_MAX_LENGTH, sendFeedback } from '../services/api'
import { FormError } from './auth/fields'

const primaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60'
const secondaryButton =
  'inline-flex items-center justify-center rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800'

/** The form, in a dialog. `page` is the name of the page it was opened from. */
function FeedbackDialog({ page, onClose }: { page: string; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const doneRef = useRef<HTMLButtonElement>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const [sent, setSent] = useState(false)
  const headingId = useId()
  const messageId = useId()
  const noteId = useId()
  const countId = useId()

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  useLayoutEffect(() => {
    if (sent) doneRef.current?.focus()
  }, [sent])

  // Close the native dialog first: until it's closed, the rest of the page
  // can't take focus back.
  function close() {
    dialogRef.current?.close()
    onClose()
  }

  const trimmed = message.trim()
  const tooLong = trimmed.length > FEEDBACK_MAX_LENGTH

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!trimmed) {
      setError('Write a message first.')
      return
    }
    if (tooLong) {
      setError(`Keep it under ${FEEDBACK_MAX_LENGTH.toLocaleString()} characters.`)
      return
    }
    try {
      setSending(true)
      setError('')
      await sendFeedback(trimmed, page)
      setSent(true)
    } catch (err) {
      setError(apiErrorMessage(err, 'Your feedback could not be sent. Try again in a moment.'))
    } finally {
      setSending(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={headingId}
      onCancel={(event) => {
        event.preventDefault()
        close()
      }}
      className="m-auto w-[min(34rem,calc(100vw-1.5rem))] rounded-xl border border-slate-700 bg-[#0d1524] p-0 text-slate-100 backdrop:bg-slate-950/80"
    >
      <div className="p-5 sm:p-6">
        <div className="flex items-start justify-between gap-4">
          <h2 id={headingId} className="text-lg font-semibold text-white">
            Send feedback
          </h2>
          <button
            type="button"
            onClick={close}
            className="rounded-lg p-1.5 text-slate-400 hover:text-white"
            aria-label="Close"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        {sent ? (
          <div role="status" className="mt-4">
            <p className="flex items-center gap-2 text-base font-medium text-emerald-200">
              <CheckCircle2 size={20} aria-hidden="true" />
              Thanks, we got it.
            </p>
            <p className="mt-2 text-sm leading-6 text-slate-300">
              Your message helps decide what to fix and build next.
            </p>
            <div className="mt-5 flex justify-end">
              <button ref={doneRef} type="button" onClick={close} className={primaryButton}>
                Close
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={submit} noValidate className="mt-3">
            <p id={noteId} className="text-sm leading-6 text-slate-300">
              What’s working, what’s confusing, what’s missing? <strong className="text-white">Don’t include passwords
              or other private information.</strong> Your message is saved with your name, email, workspace and the page
              you’re on ({page}), so whoever runs this Security Hub can reply.
            </p>

            <label htmlFor={messageId} className="mt-4 mb-2 block text-sm font-medium text-slate-200">
              Your message
            </label>
            <textarea
              id={messageId}
              rows={6}
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              aria-describedby={`${noteId} ${countId}`}
              aria-invalid={tooLong || undefined}
              className="w-full resize-y rounded-lg border border-slate-600 bg-slate-950 px-4 py-3 text-base text-white outline-none placeholder:text-slate-500 focus:border-blue-400 focus:ring-2 focus:ring-blue-400/40 aria-[invalid=true]:border-red-400"
            />
            <p id={countId} className={`mt-1 text-right text-xs ${tooLong ? 'text-red-300' : 'text-slate-400'}`}>
              {trimmed.length.toLocaleString()} / {FEEDBACK_MAX_LENGTH.toLocaleString()} characters
            </p>

            <div className="mt-2">
              <FormError message={error} />
            </div>

            <div className="mt-4 flex flex-wrap justify-end gap-3">
              <button type="button" onClick={close} className={secondaryButton}>
                Cancel
              </button>
              <button type="submit" disabled={sending} className={primaryButton}>
                {sending ? 'Sending…' : 'Send feedback'}
              </button>
            </div>
          </form>
        )}
      </div>
    </dialog>
  )
}

/** The header's "Feedback" button, on every page. */
export default function SendFeedback({ page }: { page: string }) {
  const [open, setOpen] = useState(false)
  const buttonRef = useRef<HTMLButtonElement>(null)

  function close() {
    setOpen(false)
    buttonRef.current?.focus()
  }

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex items-center gap-2 rounded-lg border border-slate-700 p-2 text-sm text-slate-300 hover:bg-slate-800 hover:text-white sm:px-3"
        aria-label="Send feedback"
      >
        <MessageSquare size={17} aria-hidden="true" />
        <span className="hidden sm:inline">Feedback</span>
      </button>
      {open && <FeedbackDialog page={page} onClose={close} />}
    </>
  )
}
