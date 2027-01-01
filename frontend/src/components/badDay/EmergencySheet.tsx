import { useLayoutEffect, useRef } from 'react'
import { ArrowLeft, Printer } from 'lucide-react'

import { RECOVERY_PAGES } from '../../data/badDay'

const TO_FILL_IN: [title: string, hint: string][] = [
  ['My bank’s fraud number', 'It’s on the back of the card'],
  ['Another bank or card', 'Same place'],
  ['My phone company’s number', 'It’s on a bill, or on their website'],
  ['Someone I trust, to help me think', 'Their number, for when my phone is gone'],
  ['Who fixes our computers', 'If there is someone'],
  ['Where my recovery codes are', 'The place, never the codes'],
]

/** A page to print and fill in by hand. Nothing on it is typed in or stored. */
export default function EmergencySheet({ onBack }: { onBack: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(() => heading.current?.focus(), [])
  return (
    <div className="space-y-6">
      <div className="space-y-4 text-sm leading-6 text-slate-300 print:hidden">
        <p>Print it, fill it in by hand and keep it where you’d find it without your phone. Security Hub doesn’t store any of it.</p>
        <div className="flex flex-wrap gap-3">
          <button type="button" onClick={onBack} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-600 px-5 py-2.5 text-slate-100 hover:bg-slate-800">
            <ArrowLeft size={16} aria-hidden="true" />
            Back
          </button>
          <button type="button" onClick={() => window.print()} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700">
            <Printer size={16} aria-hidden="true" />
            Print or save as PDF
          </button>
        </div>
      </div>

      <article className="space-y-4 rounded-xl bg-white p-6 text-sm leading-6 text-slate-800 sm:p-8 print:rounded-none print:p-0">
        <header>
          <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold text-slate-950 outline-none">If I get hacked or scammed</h1>
          <p>Money first, then email, then the phone number, then everything else.</p>
          <p className="mt-2 border-l-4 border-slate-400 pl-3 font-medium">Never write a password, a PIN or a code on this page.</p>
        </header>
        {TO_FILL_IN.map(([title, hint]) => (
          <div key={title} className="break-inside-avoid">
            <p><span className="font-semibold text-slate-950">{title}</span> · {hint}</p>
            <div aria-hidden="true" className="h-8 border-b border-slate-500" />
          </div>
        ))}
        <section className="break-inside-avoid">
          <h2 className="font-semibold text-slate-950">Pages for getting an account back</h2>
          <ul className="mt-1 space-y-1">
            {RECOVERY_PAGES.map((page) => (
              <li key={page.url}>{page.label}<br /><span className="break-all text-xs">{page.url}</span></li>
            ))}
          </ul>
        </section>
        <p>If someone calls me about this, I hang up and call back on a number from this page.</p>
      </article>
    </div>
  )
}
