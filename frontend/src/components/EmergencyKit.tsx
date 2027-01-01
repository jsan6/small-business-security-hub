import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft, Printer } from 'lucide-react'

import { LINES, LONGEST_LINE, looksSecret, type Line } from '../data/emergencyKit'
import { getOnlineAccounts } from '../services/onlineAccounts'
import { todayISO } from '../utils/dates'
import { formatDate } from '../utils/report'

const quiet = 'inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-600 px-5 py-2.5 text-slate-100 hover:bg-slate-800'

/** What's printed: what was typed, or a line to fill in by hand. */
function Printed({ line, typed }: { line: Line; typed: string }) {
  return (
    <div className="break-inside-avoid">
      <p className="font-semibold text-slate-950">{line.title}</p>
      {typed ? <p className="break-words">{typed}</p> : <div className="h-8 border-b border-slate-500"><span className="sr-only">Empty: write it by hand</span></div>}
    </div>
  )
}

/** One page that says where things are. Typed here only to print it: nothing is saved or sent. */
export default function EmergencyKit({ userId, onBack }: { userId: number; onBack: () => void }) {
  const [typed, setTyped] = useState<Record<string, string>>({})
  const [withAccounts, setWithAccounts] = useState(false)
  const [accounts, setAccounts] = useState<string[]>([])
  const heading = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(() => heading.current?.focus(), [])

  // A help, not a need: without the list, the page is the same.
  useEffect(() => {
    let current = true
    getOnlineAccounts().then((page) => {
      if (current) setAccounts(page.accounts.filter((one) => one.user_id === userId && one.importance === 'high' && !one.unreadable).map((one) => one.name))
    }, () => {})
    return () => {
      current = false
    }
  }, [userId])

  const secret = (line: Line) => looksSecret(typed[line.key] ?? '', line.phone)
  const shown = (line: Line) => (secret(line) ? '' : (typed[line.key] ?? '').trim())

  return (
    <div className="mx-auto max-w-3xl space-y-6 print:max-w-none">
      <div className="space-y-5 text-sm leading-6 text-slate-300 print:hidden">
        <h1 ref={heading} tabIndex={-1} className="text-3xl font-semibold tracking-tight text-white outline-none">Emergency kit</h1>
        <p>One page that says where things are, for a day without your phone, or for someone who has to help you. Type what you like, or leave it empty and write it by hand.</p>
        <p className="font-medium text-amber-100">Nothing you type here is saved or sent: when you leave, it’s gone. Write where a password or code is kept, never the password or code.</p>
        <form className="space-y-6" autoComplete="off" onSubmit={(event) => event.preventDefault()}>
          {LINES.map((group) => (
            <fieldset key={group.title} className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <legend className="px-1 font-semibold text-white">{group.title}</legend>
              {group.lines.map((line) => {
                const wrong = secret(line)
                return (
                  <div key={line.key}>
                    <label htmlFor={`kit-${line.key}`} className="block font-medium text-slate-200">{line.title}</label>
                    {/* No spell check: some browsers send what you type to a server for it. */}
                    <input id={`kit-${line.key}`} type="text" maxLength={LONGEST_LINE} spellCheck={false} autoComplete="off" value={typed[line.key] ?? ''}
                      aria-invalid={wrong || undefined} aria-describedby={`kit-${line.key}-hint`}
                      onChange={(event) => setTyped({ ...typed, [line.key]: event.target.value })}
                      className="mt-1 block min-h-11 w-full rounded-lg border border-slate-600 bg-slate-950 px-3 text-base text-slate-100 aria-[invalid=true]:border-amber-300" />
                    <p id={`kit-${line.key}-hint`} className={wrong ? 'mt-1 text-amber-100' : 'mt-1 text-slate-400'}>
                      {wrong ? 'This looks like a password, PIN or code, so it isn’t on the page. Write where it’s kept instead.' : line.hint}
                    </p>
                  </div>
                )
              })}
            </fieldset>
          ))}
          {accounts.length > 0 && (
            <label className="flex min-h-11 cursor-pointer items-start gap-3">
              <input type="checkbox" checked={withAccounts} onChange={(event) => setWithAccounts(event.target.checked)} className="mt-0.5 h-5 w-5 shrink-0" />
              <span>Add the names of my {accounts.length === 1 ? 'most important account' : `${accounts.length} most important accounts`}, from Online accounts. Whoever finds the page can read them too.</span>
            </label>
          )}
        </form>
        <div className="flex flex-wrap gap-3">
          <button type="button" onClick={onBack} className={quiet}><ArrowLeft size={16} aria-hidden="true" /> Back to Guides</button>
          <button type="button" onClick={() => window.print()} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700"><Printer size={16} aria-hidden="true" /> Print</button>
        </div>
        <p>Keep it at home, where you’d find it without your phone, and tell one person you trust where that is. Printing it as a PDF leaves a file on this computer.</p>
      </div>

      <article aria-label="The page that’s printed" className="space-y-5 rounded-xl bg-white p-6 text-sm leading-6 text-slate-800 sm:p-8 print:rounded-none print:p-0">
        <header>
          <h2 className="text-2xl font-semibold text-slate-950">Emergency kit</h2>
          <p>Made on {formatDate(todayISO())}. Look once a year whether it’s still right.</p>
          <p className="mt-2 border-l-4 border-slate-400 pl-3 font-medium">Never write a password, a PIN or a code on this page.</p>
        </header>
        {LINES.map((group) => (
          <section key={group.title} className="space-y-3">
            <h3 className="text-base font-semibold text-slate-950">{group.title}</h3>
            {group.lines.map((line) => <Printed key={line.key} line={line} typed={shown(line)} />)}
          </section>
        ))}
        {withAccounts && accounts.length > 0 && (
          <section className="break-inside-avoid">
            <h3 className="text-base font-semibold text-slate-950">Accounts that matter most</h3>
            <ul className="mt-1 list-disc break-words pl-5">{accounts.map((name, index) => <li key={index}>{name}</li>)}</ul>
          </section>
        )}
        <p>If someone calls about any of this, hang up and call back on a number from this page.</p>
      </article>
    </div>
  )
}
