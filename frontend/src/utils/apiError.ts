import axios from 'axios'

/** What to say when a request got no answer: the server is off, the network is down, or it timed out. */
export function unreachableMessage(dev: boolean): string {
  return dev
    ? 'We couldn’t reach the API. Check that the backend is running.'
    : 'Couldn’t reach Security Hub. Check your connection and try again.'
}

/** Did the request get no answer from Security Hub? */
function gotNoAnswer(error: unknown, dev: boolean): boolean {
  if (!axios.isAxiosError(error) || axios.isCancel(error)) return false
  if (!error.response) return true
  // In development, Vite answers for a stopped backend with an empty 5xx.
  return dev && error.response.status >= 500 && !error.response.data
}

/** Did Security Hub look at the request and say no? Trying again won't help. "Slow down" (429) isn't a no. */
export function wasRefused(error: unknown): boolean {
  const status = axios.isAxiosError(error) ? error.response?.status : undefined
  return status !== undefined && status >= 400 && status < 500 && status !== 429
}

/** `message`, unless the request got no answer. For pages with their own wording for every other error. */
export function messageUnlessUnreachable(error: unknown, message: string, dev: boolean): string {
  return gotNoAnswer(error, dev) ? unreachableMessage(dev) : message
}

/** The API's error message, if it sent one. `dev` picks the wording for developers. */
export function errorText(error: unknown, fallback: string, dev: boolean): string {
  if (gotNoAnswer(error, dev)) return unreachableMessage(dev)
  if (!axios.isAxiosError(error) || axios.isCancel(error)) return fallback

  const detail = error.response?.data?.detail

  if (typeof detail === 'string') return detail
  if (detail && typeof detail.message === 'string') return detail.message

  if (Array.isArray(detail) && detail.length > 0) {
    // FastAPI validation errors: [{ loc, msg }, ...]
    return detail.map((item: { msg?: string }) => item.msg).filter(Boolean).join(' ')
  }

  return fallback
}
