/** A date in the browser's time zone, as YYYY-MM-DD. */
export function localDateISO(date: Date) {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

/** Today's date in the browser's time zone, as YYYY-MM-DD. */
export function todayISO() {
  return localDateISO(new Date())
}

/** The date this many days from today in the browser's time zone, as YYYY-MM-DD. */
export function daysAheadISO(days: number) {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return localDateISO(date)
}

function count(n: number, word: string) {
  return `${n} ${word}${n === 1 ? '' : 's'}`
}

/** How long ago a time was, like "2 hours ago". */
export function ago(iso: string) {
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${count(minutes, 'minute')} ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${count(hours, 'hour')} ago`
  return `${count(Math.round(hours / 24), 'day')} ago`
}

/** "Dec 30", from "2026-12-30". */
export function shortDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}
