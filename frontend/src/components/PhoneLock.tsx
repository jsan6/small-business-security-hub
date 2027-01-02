import { useId, useState } from 'react'
import { ExternalLink } from 'lucide-react'

import { usAdvice } from '../utils/country'
import { useWorkspace } from '../workspace'
import { companyFor, PHONE_COMPANIES } from '../data/phoneCompanies'

/** How to lock a phone number at the phone company, for the company you choose. */
export default function PhoneLock({ name }: { name?: string | null }) {
  // The companies we have steps for are in the US. Elsewhere the general steps are shown, without the US page.
  const us = usAdvice(useWorkspace().country)
  const [company, setCompany] = useState(() => (us ? companyFor(name) : 'other'))
  const id = useId()
  const guide = PHONE_COMPANIES[company]
  return (
    <div className="space-y-2 text-sm leading-6 text-body">
      <p>A thief who talks the phone company into moving your number to their SIM gets your calls and your texted codes. A lock stops that.</p>
      {us && <><label htmlFor={id} className="block font-medium text-ink">Which phone company?</label>
      <select id={id} value={company} onChange={(event) => setCompany(event.target.value)} className="block w-full max-w-sm field px-3 py-2.5 text-sm text-ink">
        {Object.entries(PHONE_COMPANIES).map(([key, { label }]) => <option key={key} value={key}>{label}</option>)}
      </select></>}
      <ol className="list-decimal space-y-1 pl-5">{guide.steps.map((step) => <li key={step}>{step}</li>)}</ol>
      <ul className="list-disc space-y-1 pl-5 text-quiet">
        {guide.know.map((line) => <li key={line}>{line}</li>)}
        <li>If someone calls and asks you to turn a lock off or read out a code, hang up. That’s a scam.</li>
      </ul>
      {us ? <a href={guide.link.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-link hover:underline">
        {guide.link.label} <ExternalLink size={13} aria-hidden="true" /><span className="sr-only">(opens a new tab)</span>
      </a> : <p className="text-quiet">We have steps for the big companies in the US. For yours, these general ones should help.</p>}
    </div>
  )
}
