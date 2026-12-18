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
