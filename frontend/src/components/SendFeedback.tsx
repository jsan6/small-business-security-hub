import { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { CheckCircle2, MessageSquare, X } from 'lucide-react'

import { apiErrorMessage, FEEDBACK_MAX_LENGTH, sendFeedback } from '../services/api'
import { countUse } from '../utils/pageCounts'
import { FormError } from './auth/fields'

/** What it's about, if they pick one. It goes in front of the message. */
const ABOUT = ['Something’s confusing', 'Something doesn’t work', 'Something’s missing', 'I like something']

const primaryButton = 'btn btn-main'
const secondaryButton = 'btn btn-quiet'

/** The form, in a dialog. `page` is the name of the page it was opened from. */
function FeedbackDialog({ page, onClose }: { page: string; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const doneRef = useRef<HTMLButtonElement>(null)
  const [message, setMessage] = useState('')
  const [about, setAbout] = useState('')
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
  const whole = about ? `${about}: ${trimmed}` : trimmed
  const tooLong = whole.length > FEEDBACK_MAX_LENGTH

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
      await sendFeedback(whole, page)
      setSent(true)
    } catch (err) {
      setError(apiErrorMessage(err, 'Your feedback couldn’t be sent. Try again in a moment.'))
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
      className="m-auto w-[min(34rem,calc(100vw-1.5rem))] card p-0 text-ink backdrop:bg-sunken"
    >
      <div className="p-5 sm:p-6">
        <div className="flex items-start justify-between gap-4">
          <h2 id={headingId} className="text-lg font-semibold text-ink">
            Send feedback
          </h2>
          <button
            type="button"
            onClick={close}
            className="rounded-lg p-1.5 text-quiet hover:text-ink"
            aria-label="Close"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        {sent ? (
          <div role="status" className="mt-4">
            <p className="flex items-center gap-2 text-base font-medium text-good">
              <CheckCircle2 size={20} aria-hidden="true" />
              Thanks, we got it.
            </p>
            <p className="mt-2 text-sm leading-6 text-body">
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
            <p id={noteId} className="text-sm leading-6 text-body">
              What’s working, what’s confusing, what’s missing? <strong className="text-ink">Leave out passwords
              and other private things.</strong> Your message is saved with your name, email, workspace and the page
              you’re on ({page}), so whoever runs this Security Hub can reply.
            </p>

            <fieldset className="mt-4">
              <legend className="mb-2 text-sm font-medium text-ink">What is it about? <span className="font-normal text-quiet">(optional)</span></legend>
              <div className="flex flex-wrap gap-x-5">
                {ABOUT.map((one) => (
                  <label key={one} className="flex min-h-11 items-center gap-2 text-sm text-ink">
                    <input type="radio" name={`${messageId}-about`} checked={about === one} onChange={() => setAbout(one)} className="h-4 w-4 accent-accent" /> {one}
                  </label>
                ))}
              </div>
            </fieldset>

            <label htmlFor={messageId} className="mt-4 mb-2 block text-sm font-medium text-ink">
              Your message
            </label>
            <textarea
              id={messageId}
              rows={6}
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              aria-describedby={`${noteId} ${countId}`}
              aria-invalid={tooLong || undefined}
              className="w-full resize-y field px-4 py-3 text-base text-ink outline-none placeholder:text-quiet focus:border-accent-line focus:ring-2 focus:ring-accent-line aria-[invalid=true]:border-bad-line"
            />
            <p id={countId} className={`mt-1 text-right text-xs ${tooLong ? 'text-bad' : 'text-quiet'}`}>
              {whole.length.toLocaleString()} / {FEEDBACK_MAX_LENGTH.toLocaleString()} characters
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

/** The header's "Feedback" button, and the same form behind `words` at the bottom of every page. */
export default function SendFeedback({ page, words }: { page: string; words?: string }) {
  const [open, setOpen] = useState(false)
  const buttonRef = useRef<HTMLButtonElement>(null)

  function close() {
    setOpen(false)
    buttonRef.current?.focus()
  }

  function show() {
    countUse('button:tell_us')
    setOpen(true)
  }

  return (
    <>
      {words ? (
        <button ref={buttonRef} type="button" onClick={show} className="inline-flex min-h-11 items-center font-medium text-link underline-offset-2 hover:underline sm:min-h-0">{words}</button>
      ) : (
      <button
        ref={buttonRef}
        type="button"
        onClick={show}
        className="inline-flex items-center gap-2 rounded-lg border border-line p-2 text-sm text-body hover:bg-raised hover:text-ink sm:px-3"
        aria-label="Send feedback"
      >
        <MessageSquare size={17} aria-hidden="true" />
        <span className="hidden sm:inline">Feedback</span>
      </button>
      )}
      {open && <FeedbackDialog page={page} onClose={close} />}
    </>
  )
}
