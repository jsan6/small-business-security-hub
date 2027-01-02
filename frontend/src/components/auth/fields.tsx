import { useId, useState, type InputHTMLAttributes, type ReactNode } from 'react'
import { AlertTriangle, Eye, EyeOff } from 'lucide-react'

const inputClass =
  'w-full rounded-lg border bg-sunken px-4 py-3 text-base text-ink outline-none placeholder:text-quiet focus:border-accent-line focus:ring-2 focus:ring-accent-line aria-[invalid=true]:border-bad-line'

/** A labelled text input with an optional hint. */
export function TextField({
  label,
  hint,
  invalid,
  ...props
}: {
  label: string
  hint?: ReactNode
  invalid?: boolean
} & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId()
  const hintId = `${id}-hint`

  return (
    <div>
      <label htmlFor={id} className="mb-2 block text-sm font-medium text-ink">
        {label}
      </label>
      <input
        id={id}
        aria-invalid={invalid || undefined}
        aria-describedby={hint ? hintId : undefined}
        className={`${inputClass} border-line-strong`}
        {...props}
      />
      {hint && (
        <p id={hintId} className="mt-2 text-sm text-quiet">
          {hint}
        </p>
      )}
    </div>
  )
}

/** A 6-digit authenticator code, or a recovery code like 7KQ4-M2XD-9WPH. */
export function CodeField({
  label = 'Two-step code',
  hint = 'The 6-digit code from your authenticator app, or one of your recovery codes.',
  ...props
}: {
  label?: string
  hint?: ReactNode
  invalid?: boolean
} & Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>) {
  return (
    <TextField
      label={label}
      hint={hint}
      type="text"
      autoComplete="one-time-code"
      autoCapitalize="characters"
      autoCorrect="off"
      spellCheck={false}
      maxLength={20}
      {...props}
    />
  )
}

/** A password input with a show/hide toggle. */
export function PasswordField({
  label,
  hint,
  invalid,
  ...props
}: {
  label: string
  hint?: ReactNode
  invalid?: boolean
} & Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>) {
  const id = useId()
  const hintId = `${id}-hint`
  const [visible, setVisible] = useState(false)

  return (
    <div>
      <label htmlFor={id} className="mb-2 block text-sm font-medium text-ink">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          type={visible ? 'text' : 'password'}
          aria-invalid={invalid || undefined}
          aria-describedby={hint ? hintId : undefined}
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          className={`${inputClass} border-line-strong pr-14`}
          {...props}
        />
        <button
          type="button"
          onClick={() => setVisible((current) => !current)}
          aria-pressed={visible}
          aria-controls={id}
          aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          className="absolute inset-y-0 right-0 flex w-12 items-center justify-center rounded-r-lg text-body hover:text-ink"
        >
          {visible ? <EyeOff size={19} /> : <Eye size={19} />}
        </button>
      </div>
      {hint && (
        <p id={hintId} className="mt-2 text-sm text-quiet">
          {hint}
        </p>
      )}
    </div>
  )
}

/** An error message that screen readers announce as soon as it appears. */
export function FormError({ message }: { message: string }) {
  return (
    <div role="alert" aria-live="assertive" className="min-h-0">
      {message && (
        <p className="flex items-start gap-3 rounded-lg border border-bad-line bg-bad-soft p-3 text-sm text-bad">
          <AlertTriangle size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{message}</span>
        </p>
      )}
    </div>
  )
}
