import { useId, useState } from 'react'
import { AppWindow, Info } from 'lucide-react'

import type { DeviceApp, DeviceAppList } from '../services/api'

function formatDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

const ABOUT_MENU = new Set(['chrome', 'edge', 'brave', 'opera', 'vivaldi', 'firefox', 'thunderbird'])
const OFFICE = new Set(['word', 'excel', 'powerpoint', 'outlook'])

function howTo(app: DeviceApp) {
  if (ABOUT_MENU.has(app.key)) return `Open ${app.name}. In the menu at the top, click its name, then “About ${app.name}”. It looks for an update. Restart it if it asks.`
  if (OFFICE.has(app.key)) return `Open ${app.name}. In the menu at the top, click Help, then “Check for Updates”. If you got it from the App Store, update it there.`
  return `Open ${app.name} and look in its menus for “Check for Updates”. If you got it from the App Store, update it there.`
}

/** The public list names apps, never the version that fixes them, so this may never say more than "may". */
export default function DeviceApps({ list, device }: { list: DeviceAppList; device: string }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const affected = list.apps.filter((app) => app.may)
  if (list.apps.length === 0) return null

  return (
    <section aria-label={`Apps on ${device}`} className="mt-4 text-sm">
      {affected.length > 0 && (
        <div className="rounded-lg border border-amber-700/50 bg-amber-500/5 p-3 leading-6 text-slate-200">
          <h4 className="flex items-start gap-2 font-medium text-white">
            <Info size={16} className="mt-1 shrink-0 text-amber-300" aria-hidden="true" />
            {affected.length === 1 ? 'One app may need an update' : `${affected.length} apps may need an update`}
          </h4>
          <p className="mt-1">
            Attackers have used a weakness in these apps, listed after your version was first seen here. Yours may be affected. Installing the
            latest update is what helps.
          </p>
          <ul className="mt-3 space-y-3">
            {affected.map((app) => (
              <li key={app.key}>
                <p className="font-medium text-white">{app.name} <span className="font-normal text-slate-400">{app.version}</span></p>
                <p>{howTo(app)}</p>
                <p className="text-slate-400">
                  On the list since {formatDate(app.may!.added)}: {app.may!.name}{' '}
                  <a href={`https://nvd.nist.gov/vuln/detail/${encodeURIComponent(app.may!.id)}`} target="_blank" rel="noopener noreferrer" className="text-cyan-300 underline">
                    {app.may!.id}<span className="sr-only"> (opens the public database in a new tab)</span>
                  </a>
                </p>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-slate-400">This goes away after the next report with a newer version.</p>
        </div>
      )}
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}
        className={`${affected.length > 0 ? 'mt-3 ' : ''}inline-flex items-center gap-1.5 font-medium text-cyan-300 hover:underline`}>
        <AppWindow size={15} aria-hidden="true" />
        {open ? 'Hide the app versions' : `App versions (${list.apps.length})`}
      </button>
      <div id={id}>
        {open && (
          <>
            <ul className="mt-3 divide-y divide-slate-800 rounded-lg border border-slate-800">
              {list.apps.map((app) => (
                <li key={app.key} className="flex flex-wrap justify-between gap-x-4 p-3">
                  <span className="text-slate-100">{app.name} {app.version}</span>
                  <span className="text-slate-400">{app.may ? 'May need an update' : `This version since ${formatDate(app.since)}`}</span>
                </li>
              ))}
            </ul>
            <p className="mt-2 leading-5 text-slate-400">
              {list.list_date
                ? 'We compare these with CISA’s public list of weaknesses that attackers have used. We only notice what’s listed after the date shown, so this can’t tell you that an app is up to date. Turn on automatic updates in each app. CISA isn’t involved in Security Hub and doesn’t endorse it.'
                : 'This Security Hub doesn’t have the public list of known weaknesses yet, so nothing was compared.'}{' '}
              The checker looks for 16 well-known apps only, and reads nothing about any other app.
            </p>
          </>
        )}
      </div>
    </section>
  )
}
