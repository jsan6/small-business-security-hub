import { useState } from 'react'
import { Info } from 'lucide-react'

import { changeDevice, type NetworkDevice } from '../../services/network'
import { day, focusSoon, linkButton, secondaryButton, type Actions } from './ui'

/** The list names models, never versions, so this may never say more than "may". */
export default function Weakness({ device, actions }: { device: NetworkDevice; actions: Actions }) {
  const [open, setOpen] = useState(false)
  const known = device.weaknesses
  if (!known?.count || known.settled) return null
  const id = `weakness-${device.id}`

  async function updated() {
    const page = await actions.change(() => changeDevice(device.id, { steps: { known: true } }), 'That couldn’t be saved. Try again.')
    if (page) {
      actions.say(`${device.called}: updated. You’ll hear about it again if something newer is listed.`)
      focusSoon(`device-${device.id}`)
    }
  }

  return (
    <section aria-labelledby={id} className="mt-3 rounded-lg border border-amber-700/50 bg-amber-500/5 p-3 text-sm leading-6 text-slate-200 md:ml-[3.25rem]">
      <h4 id={id} tabIndex={-1} className="flex items-start gap-2 font-medium text-white focus:outline-none">
        <Info size={16} className="mt-1 shrink-0 text-amber-300" aria-hidden="true" />
        This model may be affected by a known weakness
      </h4>
      <p className="mt-1">
        {device.model} is on CISA’s public list of weaknesses that attackers have used somewhere. The list doesn’t say which
        versions, so yours may be fixed already. Installing the latest update is what helps.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <button type="button" onClick={() => void updated()} className={secondaryButton}>I’ve updated it</button>
        <button type="button" aria-expanded={open} aria-controls={`${id}-more`} onClick={() => setOpen(!open)} className={linkButton}>
          {open ? 'Hide the details' : 'How, and what the list says'}
        </button>
      </div>
      <div id={`${id}-more`}>
        {open && (
          <>
            <ol className="mt-3 list-decimal space-y-1 pl-5">
              <li>{device.is_router
                ? 'Open your router’s app or settings page and look for “Update” or “Firmware”.'
                : 'Open its app, or its own settings, and look for “Update”, “Software” or “Firmware”.'}</li>
              <li>Install what’s there, and turn on automatic updates if it offers them.</li>
              <li>No updates for years? Then its maker has probably stopped making them. Plan to replace it.</li>
            </ol>
            <h5 className="mt-3 font-medium text-white">On the list</h5>
            <ul className="mt-1 space-y-1 text-slate-300">
              {known.found.map((item) => (
                <li key={item.id}>
                  {item.name}, listed {day(`${item.added}T12:00:00`)} {item.added.slice(0, 4)}{' '}
                  <a href={`https://nvd.nist.gov/vuln/detail/${encodeURIComponent(item.id)}`} target="_blank" rel="noopener noreferrer" className={linkButton}>
                    {item.id}<span className="sr-only"> (opens the public database in a new tab)</span>
                  </a>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-slate-400">CISA, a US government agency, publishes this list for everyone. It isn’t involved in Security Hub and doesn’t endorse it.</p>
            {known.count > known.found.length && <p className="mt-1 text-slate-400">And {known.count - known.found.length} older.</p>}
          </>
        )}
      </div>
    </section>
  )
}
