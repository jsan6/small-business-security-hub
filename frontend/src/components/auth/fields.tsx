import { useId, useState, type InputHTMLAttributes, type ReactNode } from 'react'
import { AlertTriangle, Eye, EyeOff } from 'lucide-react'

const inputClass =
  'w-full rounded-lg border bg-slate-950 px-4 py-3 text-base text-white outline-none placeholder:text-slate-500 focus:border-blue-400 focus:ring-2 focus:ring-blue-400/40 aria-[invalid=true]:border-red-400'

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
      <label htmlFor={id} className="mb-2 block text-sm font-medium text-slate-200">
        {label}
      </label>
      <input
        id={id}
        aria-invalid={invalid || undefined}
        aria-describedby={hint ? hintId : undefined}
        className={`${inputClass} border-slate-600`}
        {...props}
      />
      {hint && (
        <p id={hintId} className="mt-2 text-sm text-slate-400">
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
      <label htmlFor={id} className="mb-2 block text-sm font-medium text-slate-200">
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
          className={`${inputClass} border-slate-600 pr-14`}
          {...props}
        />
        <button
          type="button"
          onClick={() => setVisible((current) => !current)}
          aria-pressed={visible}
          aria-controls={id}
          aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          className="absolute inset-y-0 right-0 flex w-12 items-center justify-center rounded-r-lg text-slate-300 hover:text-white"
        >
          {visible ? <EyeOff size={19} /> : <Eye size={19} />}
        </button>
      </div>
      {hint && (
        <p id={hintId} className="mt-2 text-sm text-slate-400">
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
        <p className="flex items-start gap-3 rounded-lg border border-red-400/40 bg-red-500/10 p-3 text-sm text-red-200">
          <AlertTriangle size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{message}</span>
        </p>
      )}
    </div>
  )
}
