import { useEffect, useState } from 'react'
import { CalendarCheck } from 'lucide-react'

import { apiErrorMessage } from '../services/api'
import { calendarDone, calendarMove, getCalendar, turnCalendarOff, turnCalendarOn, type CalendarItem, type CalendarKey, type SecurityCalendar as Calendar } from '../services/calendar'
import { daysAheadISO, shortDate, todayISO } from '../utils/dates'
import { useLoading } from '../utils/useLoading'
import { useWorkspace } from '../workspace'
import LoadError from './LoadError'

const quiet = 'min-h-11 rounded-lg border border-slate-600 px-4 py-2.5 font-medium text-slate-100 hover:border-cyan-400 disabled:opacity-60'
type Say = ReturnType<typeof useWorkspace>['say']

/** The names are the same as in the bell. */
const ITEMS: Record<CalendarKey, { title: string; often: string; how: (say: Say) => string }> = {
  backup: { title: 'Check that your backup works', often: 'Every month', how: () => 'Open your backup and look for a file you changed this week. A backup nobody opened may be empty.' },
  router: { title: 'Look for a router update', often: 'Every 3 months', how: (say) => say('Open the router’s app or page and install what’s new. Ask whoever looks after the office network, if that isn’t you.', 'Open your router’s app or page and install what’s new. Many can do it by themselves: turn that on while you’re there.') },
  devices: { title: 'Update what doesn’t update itself', often: 'Every 3 months', how: (say) => say('Printers, cameras, meeting room screens and older phones or tablets.', 'TVs, cameras, printers, game consoles and older phones or tablets.') },
  access: { title: 'Go through who has access', often: 'Every year', how: (say) => say('Who can sign in here, to shared accounts, to email and to the Wi-Fi? Take out people who left.', 'Who can sign in here, to shared accounts and to the Wi-Fi? Take out whoever doesn’t need it any more.') },
}

function When({ item }: { item: CalendarItem }) {
  const due = item.next_on <= todayISO()
  return (
    <p className={due ? 'font-medium text-amber-100' : 'text-slate-400'}>
      {due ? 'Ready when you are' : `Next: ${shortDate(item.next_on)}${item.next_on.slice(0, 4) === todayISO().slice(0, 4) ? '' : `, ${item.next_on.slice(0, 4)}`}`}
      {item.done_on && ` · Last done ${shortDate(item.done_on)}, ${item.done_on.slice(0, 4)}`}
    </p>
  )
}

/** A few things worth doing again and again. For owners. */
export default function SecurityCalendar() {
  const { say } = useWorkspace()
  const [calendar, setCalendar] = useState<Calendar | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [said, setSaid] = useState('')
  const loading = useLoading('We couldn’t load your security calendar.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getCalendar().then((answer) => {
      if (!current) return
      setCalendar(answer)
      loaded()
    }, (problem) => current && failed(problem))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  async function change(work: () => Promise<Calendar>, done: string) {
    setBusy(true)
    setError('')
    setSaid('')
    try {
      setCalendar(await work())
      setSaid(done)
    } catch (problem) {
      setError(apiErrorMessage(problem, 'That didn’t work. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="calendar-heading" className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 text-sm leading-6 text-slate-300 sm:p-6">
      <div>
        <h2 id="calendar-heading" className="flex items-center gap-2 text-lg font-semibold text-white"><CalendarCheck size={18} className="text-cyan-300" aria-hidden="true" /> Security calendar</h2>
        <p className="mt-1 max-w-3xl">Four small things that are easy to forget. When one is due, the bell says so once, and so does the weekly email if you get it. Not now? Snooze it, or leave it: the bell stops by itself after a month.</p>
      </div>
      <LoadError loading={loading} />
      {error && <p role="alert" className="text-red-200">{error}</p>}
      <p role="status" className={said ? 'text-emerald-200' : 'sr-only'}>{said}</p>
      {calendar && (calendar.on ? (
        <>
          <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800">
            {calendar.items.map((item) => {
              const about = ITEMS[item.key]
              return (
                <li key={item.key} className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 p-4">
                  <div className="min-w-0 flex-1 basis-72">
                    <h3 className="font-medium text-white">{about.title} <span className="font-normal text-slate-400">· {about.often}</span></h3>
                    <p>{about.how(say)}</p>
                    <When item={item} />
                  </div>
                  <div className="flex flex-wrap gap-3">
                    <button type="button" disabled={busy} aria-label={`Done: ${about.title}`} className={quiet} onClick={() => void change(() => calendarDone(item.key), 'Good. We’ll remind you next time.')}>Done today</button>
                    {item.next_on <= todayISO() && <button type="button" disabled={busy} aria-label={`In two weeks: ${about.title}`} className={quiet} onClick={() => void change(() => calendarMove(item.key, daysAheadISO(14)), 'Moved by two weeks.')}>In two weeks</button>}
                  </div>
                </li>
              )
            })}
          </ul>
          <button type="button" disabled={busy} className="min-h-11 text-slate-400 hover:underline"
            onClick={() => void change(async () => { await turnCalendarOff(); return { on: false, items: [] } }, 'The calendar is off.')}>Turn the calendar off</button>
        </>
      ) : (
        <>
          <ul className="list-disc pl-5">{Object.values(ITEMS).map((item) => <li key={item.title}>{item.title} <span className="text-slate-400">({item.often.toLowerCase()})</span></li>)}</ul>
          <button type="button" disabled={busy} className={quiet} onClick={() => void change(turnCalendarOn, 'It’s on. The first reminder comes in about a week.')}>Turn the calendar on</button>
        </>
      ))}
    </section>
  )
}
