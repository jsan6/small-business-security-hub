// The demo: the whole app, on answers that were recorded from made-up people (backend/tests/demo_data.py).
// Nothing is asked of the server: every request is answered here, and every change is refused.
// Closing or reloading the page starts it again.
import type { AxiosAdapter, InternalAxiosRequestConfig } from 'axios'
import { AxiosError } from 'axios'

export type DemoName = 'home' | 'business'

/** The day the recording was made. Dates are moved along, so it always looks like today. */
const RECORDED_ON = '2027-01-01'
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

const utc = (iso: string) => {
  const [year, month, day] = iso.split('-').map(Number)
  return Date.UTC(year, month - 1, day)
}

/** Every date in the recording, in numbers and in words, moved so that its last day is today. */
export function movedTo(text: string, today: string): string {
  const days = Math.round((utc(today) - utc(RECORDED_ON)) / 86_400_000)
  const move = (time: number) => new Date(time + days * 86_400_000)
  return text
    .replace(/\b\d{4}-\d{2}-\d{2}(?=["T])/g, (date) => move(utc(date)).toISOString().slice(0, 10))
    .replace(/\b([A-Z][a-z]{2,8}) (\d{1,2}), (\d{4})\b/g, (words, name: string, day: string, year: string) => {
      const month = MONTHS.findIndex((one) => one === name || one.slice(0, 3) === name)
      if (month < 0) return words
      const date = move(Date.UTC(Number(year), month, Number(day)))
      const now = MONTHS[date.getUTCMonth()]
      return `${name.length === 3 ? now.slice(0, 3) : now} ${date.getUTCDate()}, ${date.getUTCFullYear()}`
    })
}

export const REFUSED = 'This is the demo, so nothing is saved. In your own account, this works.'
/** Changes that only the page itself asks for. Refusing them would show a problem nobody caused. */
const QUIET = ['POST /usage', 'POST /usage/pages', 'POST /auth/logout']

/** Answers like the server would, from the recording. It has no way to reach a server. */
export function answerFrom(recording: string): AxiosAdapter {
  return async (config: InternalAxiosRequestConfig) => {
    const method = (config.method ?? 'get').toUpperCase()
    const path = (config.url ?? '').split('?')[0]
    const reply = (status: number, data: unknown) => ({ data, status, statusText: '', headers: {}, config })
    const refuse = (status: number, detail: string) => {
      throw new AxiosError(detail, AxiosError.ERR_BAD_REQUEST, config, null, reply(status, { detail }))
    }
    if (method !== 'GET') return QUIET.includes(`${method} ${path}`) ? reply(204, '') : refuse(403, REFUSED)
    // Read again for every question, so nothing the page does to an answer stays.
    const answers = JSON.parse(recording) as Record<string, unknown>
    if (!Object.hasOwn(answers, path)) return refuse(404, 'The demo doesn’t have this.')
    // Wrapped is about the month that was asked for.
    const month = (config.params as { month?: string } | undefined)?.month
    return reply(200, path === '/wrapped' && month ? { ...(answers[path] as object), month } : answers[path])
  }
}

/** A place for the page's own choices, and for what's typed in a report, that's gone with the page. */
export function memoryStorage(): Storage {
  const kept = new Map<string, string>()
  return {
    get length() { return kept.size },
    clear: () => kept.clear(),
    getItem: (key) => kept.get(key) ?? null,
    key: (index) => [...kept.keys()][index] ?? null,
    removeItem: (key) => void kept.delete(key),
    setItem: (key, value) => void kept.set(key, String(value)),
  }
}
