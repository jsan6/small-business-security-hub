// Mirrors the API's rules in backend/app/security.py.
export const PASSWORD_MIN_LENGTH = 12

export const PASSWORD_HINT = `At least ${PASSWORD_MIN_LENGTH} characters. A few random words in a row makes a strong password that's easy to remember.`

/** Client-side checks that mirror the API, so problems show before submitting. */
export function newPasswordProblem(
  password: string,
  confirm: string,
  email?: string,
): string | null {
  if (password.length < PASSWORD_MIN_LENGTH) {
    return `The new password needs at least ${PASSWORD_MIN_LENGTH} characters.`
  }
  if (!password.trim()) {
    return 'The new password cannot be only spaces.'
  }
  if (email && password.trim().toLowerCase() === email.trim().toLowerCase()) {
    return 'The password cannot be your email address.'
  }
  if (password !== confirm) {
    return "The two passwords don't match."
  }
  return null
}

/** A random temporary password, e.g. "k7pq-m3xd-r9tw-h2fb" (no look-alike characters). */
export function generateTemporaryPassword() {
  const alphabet = 'abcdefghjkmnpqrstuvwxyz23456789'
  const bytes = new Uint32Array(16)
  crypto.getRandomValues(bytes)

  const chars = [...bytes].map((value) => alphabet[value % alphabet.length])

  return [0, 4, 8, 12].map((start) => chars.slice(start, start + 4).join('')).join('-')
}
