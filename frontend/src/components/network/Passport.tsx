import { useState, type ReactNode } from 'react'
import { ArrowLeft, Printer } from 'lucide-react'

import type { NetworkDevice, NetworkPerson } from '../../services/network'
import { kindOf, kindText } from '../../data/deviceKinds'
import { DOORS } from '../../data/networkDoors'
import { stepWords } from '../../data/networkSteps'
import { nextStep } from '../../data/passport'
import { day, linkButton, primaryButton, secondaryButton } from './ui'
import { useWorkspace } from '../../workspace'

const ANSWERS = { mine: 'Yours', not_mine: 'Not yours', not_sure: 'You weren’t sure' }

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-6 break-inside-avoid">
      <h2 className="border-b border-paper-line pb-1 text-lg font-semibold text-paper-ink">{title}</h2>
      <div className="mt-2 text-sm leading-6">{children}</div>
    </section>
  )
}

function Facts({ facts, className = '' }: { facts: [string, ReactNode][]; className?: string }) {
  return (
    <dl className={className}>
      {facts.filter(([, value]) => value).map(([label, value]) => (
        <div key={label} className="grid gap-x-3 py-0.5 sm:grid-cols-[12rem_1fr] print:grid-cols-[12rem_1fr]">
          <dt className="text-paper-quiet">{label}</dt>
          <dd className="min-w-0 break-words font-medium text-paper-ink">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Everything known about one device, on a page to read or print. */
export default function Passport({ device, devices, people, onBack, onShow }: {
  device: NetworkDevice
  devices: NetworkDevice[]
  people: NetworkPerson[]
  onBack: () => void
  /** Go to its row, where things can be changed. */
  onShow: () => void
}) {
  const { named } = useWorkspace()
  // Off at first: a sheet on the fridge is read by everyone who visits.
  const [addresses, setAddresses] = useState(false)
  const owner = people.find((person) => person.kind === device.whose?.kind && person.id === device.whose.id)
  const extender = device.through ? devices.find((item) => item.hardware === device.through) : undefined
  const { doors, weaknesses } = device
  const found = doors?.found
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <button type="button" onClick={onBack} className={`inline-flex items-center gap-1.5 ${linkButton}`}><ArrowLeft size={16} aria-hidden="true" /> Back to Network</button>
        <div className="flex flex-wrap items-center gap-4">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={addresses} onChange={(event) => setAddresses(event.target.checked)} className="h-4 w-4 accent-accent" />
            Print its addresses too
          </label>
          <button type="button" onClick={() => window.print()} className={primaryButton}><Printer size={16} aria-hidden="true" /> Print</button>
        </div>
      </div>

      <article className="mx-auto max-w-3xl rounded-xl bg-paper px-5 py-8 text-paper-ink wrap-anywhere sm:px-10 print:max-w-none print:rounded-none print:p-0">
        <header className="border-b-2 border-line pb-4">
          <p className="text-xs font-semibold uppercase tracking-[0.15em] text-paper-quiet">Device passport</p>
          <h1 id="passport-heading" tabIndex={-1} className="mt-1 text-2xl font-bold text-paper-ink focus:outline-none">{device.called}</h1>
          <p className="mt-1 text-sm text-paper-quiet">{kindText(device.kind, device.sure)} · as of {day(new Date().toISOString())} {new Date().getFullYear()}</p>
        </header>

        <Part title="Next step">
          <p className="font-medium text-paper-ink">{nextStep(device, (door) => DOORS[door].title)}</p>
          <button type="button" onClick={onShow} className="mt-1 font-medium text-paper-accent underline print:hidden">Go to it on the Network page</button>
        </Part>

        <Part title="What it is">
          <Facts facts={[
            ['Type', kindOf(device.kind).label],
            ['Why we think so', device.reason && `${device.reason}.`],
            ['Maker', device.maker ?? (device.private_address ? 'Hidden, because it uses a private address' : 'Unknown')],
            ['Model', device.model ?? 'It doesn’t say'],
            ['Calls itself', device.announced_names.join(', ')],
          ]} />
        </Part>

        <Part title="Whose it is">
          <Facts facts={[
            ['You said', device.answer ? ANSWERS[device.answer] : 'Nothing yet'],
            ['Belongs to', owner ? owner.name ?? 'A name that can’t be read' : 'Nobody in particular'],
            [named('In Asset Inventory as'), device.asset?.name],
            [named('On your Devices page as'), device.computer?.name ?? device.phone?.name],
          ]} />
        </Part>

        <Part title="On your network">
          <Facts facts={[
            ['Connected through', device.is_router ? 'It’s your router' : device.through ? extender?.called ?? 'A Wi-Fi extender' : 'Your router, as far as we can see'],
            ['First seen', day(device.first_seen_at)],
            ['Last seen', device.here ? 'In the latest scan' : day(device.last_seen_at)],
          ]} />
          <Facts className={addresses ? '' : 'print:hidden'} facts={[
            ['Address', device.addresses.join(', ') || 'Not known'],
            ['Hardware address', device.hardware?.toUpperCase() ?? 'Hidden by the extender it’s behind'],
          ]} />
        </Part>

        <Part title="Checks">
          <h3 className="font-semibold text-paper-ink">Steps to protect it</h3>
          {device.checklist.length ? (
            <ul>
              {device.checklist.map((step) => (
                <li key={step}>{device.steps.includes(step) ? 'Done' : 'Not done yet'}: {stepWords(device.kind, step)?.title ?? step}</li>
              ))}
            </ul>
          ) : <p>{device.is_router ? 'The router has steps of its own on the Network page.' : 'No list for this type of device.'}</p>}

          <h3 className="mt-3 font-semibold text-paper-ink">Open doors</h3>
          {!found ? <p>Not checked.</p> : !found.answered
            ? <p>It didn’t answer on {day(found.at)}, so we don’t know whether anything is open.</p>
            : found.open.length === 0
              ? <p>None on our list was open on {day(found.at)}. Other doors aren’t checked.</p>
              : (
                <>
                  <p>Open on {day(found.at)}:</p>
                  <ul className="list-disc pl-5">
                    {found.open.map((item) => (
                      <li key={item.door}>
                        {DOORS[item.door].title}{' '}
                        ({item.allowed ? 'on purpose' : item.level === 'risky' ? 'better closed' : item.level === 'look' ? 'often normal' : 'normal for this type of device'})
                      </li>
                    ))}
                  </ul>
                </>
              )}

          <h3 className="mt-3 font-semibold text-paper-ink">Known weaknesses</h3>
          <p>
            {!weaknesses ? 'Not compared. That needs its maker and model, and your word that it’s yours.'
              : !weaknesses.count ? 'The public list doesn’t name this model. Some of its entries don’t say which models they mean.'
                : weaknesses.settled ? 'Its model is on the public list, and you said you updated it since.'
                  : 'Its model is on the public list, so it may be affected. Installing the latest update is what helps.'}
          </p>
        </Part>

        <p className="mt-8 border-t border-paper-line pt-3 text-xs leading-5 text-paper-quiet">
          From what the scans saw and what you said. It isn’t a guarantee that this device is safe.
        </p>
      </article>
      <button type="button" onClick={onBack} className={`print:hidden ${secondaryButton}`}>Back to Network</button>
    </div>
  )
}
