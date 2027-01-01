import { memo, useId, useState, type FormEvent } from 'react'
import { ChevronDown, ChevronUp, Link2 } from 'lucide-react'

import {
  changeDevice, joinDevices, type Answer, type DeviceChange, type NetworkDevice, type NetworkPage, type NetworkPerson, type Place,
} from '../../services/network'
import { KINDS, kindOf, kindText } from '../../data/deviceKinds'
import { nextFor } from '../../data/networkSteps'
import { justBought } from '../../data/setupGuides'
import Doors, { DoorsNote } from './Doors'
import Weakness from './Weakness'
import { day, focusSoon, linkButton, linked, secondaryButton, selectClass, type Actions } from './ui'
import Protect, { ProtectButton } from './Protect'
import Whose from './Whose'
import { useWorkspace } from '../../workspace'

const PAGES: Record<Place, string> = { asset: 'in Asset Inventory', computer: 'on your Devices page', phone: 'on your Devices page' }

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-0.5 sm:grid-cols-[11rem_1fr] sm:gap-3">
      <dt className="text-slate-400">{label}</dt>
      <dd className="min-w-0 break-words text-slate-200">{children}</dd>
    </div>
  )
}

function Details({ device, devices, people, actions, giving }: {
  device: NetworkDevice
  devices: NetworkDevice[]
  people: NetworkPerson[]
  actions: Actions
  giving?: boolean
}) {
  const [name, setName] = useState(device.named_by_you ? device.name ?? '' : '')
  const nameId = useId()
  const kindId = useId()
  const sameId = useId()
  const extender = devices.find((item) => item.hardware && item.hardware === device.through)

  const change = (change: DeviceChange, said: string) =>
    actions.change(() => changeDevice(device.id, change), 'That couldn’t be saved. Try again.').then((page) => page && actions.say(said))

  function rename(event: FormEvent) {
    event.preventDefault()
    void change({ name: name.trim() || null }, name.trim() ? `Now called ${name.trim()}.` : 'Its own name is back.')
  }

  async function join(into: number) {
    const page = await actions.change(() => joinDevices(device.id, into), 'They couldn’t be joined. Try again.')
    if (page) {
      actions.say('Joined. They’re one device now.')
      focusSoon(`device-${into}`, 'network-heading')
    }
  }

  return (
    <div className="mt-4 space-y-4 border-t border-slate-800 pt-4 text-sm">
      <dl className="space-y-2">
        <Fact label="Why we think so">{device.reason}.</Fact>
        <Fact label="Maker">
          {device.maker ?? (device.private_address ? 'Hidden, because it uses a private address' : 'Unknown')}
        </Fact>
        {device.model && <Fact label="Model">{device.model}</Fact>}
        {device.weaknesses && (
          <Fact label="Known weaknesses">
            {!device.weaknesses.count ? 'The public list doesn’t name this model. Some of its entries don’t say which models they mean'
              : device.weaknesses.settled ? 'On the public list, and you updated it since' : 'This model may be affected'}
          </Fact>
        )}
        {device.announced_names.length > 0 && <Fact label="Calls itself">{device.announced_names.join(', ')}</Fact>}
        <Fact label="Address on your network">{device.addresses.join(', ') || (device.stands_for ? 'Not known. It answers for the devices behind it, so theirs are listed with them.' : 'Unknown')}</Fact>
        <Fact label="Hardware address">
          {device.hardware ? (
            <>
              <span className="font-mono">{device.hardware.toUpperCase()}</span>
              {device.private_address && (
                <span className="block text-slate-400">
                  A private one. Phones and computers make these up so they can’t be followed around. It’s a good thing, but it can
                  change, and then the device shows up here again.
                </span>
              )}
            </>
          ) : 'Hidden by the extender it’s behind'}
        </Fact>
        {device.through && <Fact label="Connected through">{extender?.called ?? 'A Wi-Fi extender'}</Fact>}
        <Fact label="First seen">{day(device.first_seen_at)}</Fact>
        <Fact label="Last seen">{device.here ? 'In the latest scan' : day(device.last_seen_at)}</Fact>
      </dl>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <form onSubmit={rename}>
          <label htmlFor={nameId} className="mb-1 block font-medium text-slate-200">Your name for it</label>
          <div className="flex gap-2">
            <input
              id={nameId}
              value={name}
              maxLength={80}
              onChange={(event) => setName(event.target.value)}
              placeholder={device.called}
              className="min-w-0 flex-1 rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-slate-100 placeholder:text-slate-500"
            />
            <button type="submit" className={secondaryButton}>Save</button>
          </div>
        </form>
        <div>
          <label htmlFor={kindId} className="mb-1 block font-medium text-slate-200">What is it?</label>
          <select
            id={kindId}
            value={device.kind}
            onChange={(event) => {
              const kind = event.target.value === device.guessed_kind ? null : event.target.value
              void change({ kind }, `Saved as ${kindOf(event.target.value).label}.`)
            }}
            className={`w-full ${selectClass}`}
          >
            {Object.entries(KINDS).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
          </select>
        </div>
        {!giving && device.answer !== 'not_mine' && <Whose device={device} people={people} actions={actions} />}
        {devices.length > 1 && !device.is_router && (
          <div>
            <label htmlFor={sameId} className="mb-1 block font-medium text-slate-200">Same device as…</label>
            <select id={sameId} value="" onChange={(event) => void join(Number(event.target.value))} className={`w-full ${selectClass}`}>
              <option value="" disabled>Listed twice? Choose the other</option>
              {devices.filter((item) => item.id !== device.id && !item.unreadable).map((item) => (
                <option key={item.id} value={item.id}>{item.called}{item.addresses[0] ? ` (${item.addresses[0]})` : ''}</option>
              ))}
            </select>
          </div>
        )}
      </div>

      <Doors device={device} actions={actions} />
      <button type="button" aria-label={`Device passport of ${device.called}`} onClick={() => actions.passport(device.id)} className={linkButton}>Device passport: everything on one page, to read or print</button>
    </div>
  )
}

interface RowProps {
  device: NetworkDevice
  devices: NetworkDevice[]
  people: NetworkPerson[]
  actions: Actions
  onAnswer: (devices: NetworkDevice[], answer: Answer | null) => void
  /** Choosing several at once: is this one chosen? */
  chosen?: boolean
  onChoose?: (id: number) => void
  /** The list by person: "Whose is it?" on every row. */
  giving?: boolean
  /** Its steps are open. */
  protecting?: boolean
  /** Say it if it isn't here now. */
  sayAway?: boolean
}

function DeviceRow({ device, devices, people, actions, onAnswer, chosen, onChoose, giving, protecting = false, sayAway }: RowProps) {
  const { named } = useWorkspace()
  const [open, setOpen] = useState(false)
  const { Icon } = kindOf(device.kind)
  const panelId = useId()
  const protectId = useId()
  const link = linked(device)
  const owner = people.find((person) => person.kind === device.whose?.kind && person.id === device.whose.id)
  const page = named(device.asset ? PAGES.asset : PAGES.computer)
  const detail = [
    kindText(device.kind, device.sure),
    device.maker && !device.called.includes(device.maker) ? device.maker : null,
    device.name ? null : device.addresses[0],
    giving ? null : owner?.name,
    sayAway && !device.here ? 'Not here now' : null,
  ].filter(Boolean).join(' · ')

  function showDoors() {
    setOpen(true)
    focusSoon(`doors-${device.id}`)
  }

  const joinChange = (work: () => Promise<NetworkPage>, said: string, focus: number) =>
    actions.change(work, 'That couldn’t be saved. Try again.').then((saved) => {
      if (saved) {
        actions.say(said)
        focusSoon(`device-${focus}`, 'network-heading')
      }
    })

  return (
    <li className="px-4 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-3 md:flex-nowrap">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          {onChoose && (
            <input
              type="checkbox"
              checked={chosen}
              onChange={() => onChoose(device.id)}
              aria-label={`Choose ${device.called}`}
              className="mt-2.5 h-5 w-5 shrink-0 accent-cyan-500"
            />
          )}
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-800/70 text-slate-200">
            <Icon size={20} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h3 id={`device-${device.id}`} tabIndex={-1} className="break-words font-medium text-white focus:outline-none">{device.called}</h3>
            {device.unreadable
              ? <p className="text-sm text-amber-200">Its details can’t be read here, because the key they were saved with is missing.</p>
              : <p className="break-words text-sm text-slate-400">{detail}</p>}
            {link && (
              <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-400">
                <Link2 size={13} className="shrink-0" aria-hidden="true" /> {link.name === device.called ? page.replace(/^[io]n/, (word) => (word === 'in' ? 'In' : 'On')) : `“${link.name}” ${page}`}
              </p>
            )}
          </div>
        </div>

        <div className="order-last flex w-full flex-wrap items-center gap-2 empty:hidden sm:pl-[3.25rem] md:order-none md:w-auto md:pl-0">
          {device.ask && !onChoose && !device.unreadable && (
            <div role="group" aria-label={`Do you recognize ${device.called}?`} className="flex flex-wrap gap-2">
              <button type="button" onClick={() => onAnswer([device], 'mine')} className={secondaryButton}>Yes, mine</button>
              <button type="button" onClick={() => onAnswer([device], 'not_mine')} className={secondaryButton}>No</button>
              <button type="button" onClick={() => onAnswer([device], 'not_sure')} className={secondaryButton}>Not sure</button>
            </div>
          )}
          {giving && !device.unreadable && <Whose device={device} people={people} actions={actions} inRow />}
          {!giving && !onChoose && (
            <ProtectButton
              device={device}
              open={protecting}
              controls={protectId}
              onClick={() => {
                actions.protect(protecting ? null : device.id)
                if (!protecting) focusSoon(`protect-${device.id}`)
              }}
            />
          )}
          {!giving && device.answer === 'mine' && !link && !device.maybe && !device.unreadable && (
            <button type="button" onClick={() => actions.addAsset(device)} aria-label={`Add ${device.called} to my devices`} className={nextFor(device) ? linkButton : secondaryButton}>
              Add to my devices
            </button>
          )}
        </div>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          aria-label={`Details of ${device.called}`}
          onClick={() => setOpen(!open)}
          className="inline-flex items-center shrink-0 gap-1 self-start rounded-lg px-2 py-2 md:self-auto text-sm text-slate-300 hover:text-white"
        >
          <span className="hidden sm:inline">Details</span> {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
        </button>
      </div>

      {(device.maybe_same || device.maybe) && !onChoose && (
        <div className="mt-3 rounded-lg border border-cyan-800/60 bg-cyan-500/5 p-3 text-sm text-slate-200 md:ml-[3.25rem]">
          {device.maybe_same ? (
            <>
              Is this “{device.maybe_same.name}” with a new address? That one isn’t here now, and it had the same name.{' '}
              <button
                type="button"
                className={linkButton}
                onClick={() => void joinChange(() => joinDevices(device.id, device.maybe_same!.id), 'Joined. They’re one device now.', device.maybe_same!.id)}
              >
                Yes, the same device
              </button>
            </>
          ) : device.maybe && (
            <>
              “{device.maybe.name}” is {named(PAGES[device.maybe.place])} too.{' '}
              <button
                type="button"
                className={linkButton}
                onClick={() => void joinChange(
                  () => changeDevice(device.id, { [`${device.maybe!.place}_id`]: device.maybe!.id }), 'Linked. It counts as one device.', device.id)}
              >
                It’s the same one
              </button>
              {device.answer === 'mine' && (
                <>
                  {' '}or{' '}
                  <button type="button" className={linkButton} onClick={() => actions.addAsset(device)}>add it as another one</button>
                </>
              )}
            </>
          )}
        </div>
      )}

      {!onChoose && !giving && justBought(device) && (
        <p className="mt-2 text-sm text-slate-300 md:ml-[3.25rem]">
          New here. Did you just buy it?{' '}
          <button type="button" aria-label={`Set up ${device.called} safely`} onClick={() => actions.setUp(device)} className={linkButton}>Set it up safely</button>
        </p>
      )}

      {!onChoose && <Weakness device={device} actions={actions} />}
      {!onChoose && <DoorsNote device={device} onShow={showDoors} />}

      <div id={protectId} className="md:ml-[3.25rem]">
        {protecting && !giving && (
          <Protect
            device={device}
            devices={devices}
            actions={actions}
            onDoors={showDoors}
            onClose={() => {
              actions.protect(null)
              focusSoon(`device-${device.id}`)
            }}
          />
        )}
      </div>

      <div id={panelId} className="md:ml-[3.25rem]">
        {open && (
          <>
            <Details device={device} devices={devices} people={people} actions={actions} giving={giving} />
            {device.answer && !device.is_router && (
              <p className="mt-4 text-sm text-slate-400">
                You said: {{ mine: 'mine', not_mine: 'not mine', not_sure: 'not sure' }[device.answer]}.{' '}
                <button type="button" className={linkButton} onClick={() => onAnswer([device], null)}>Ask me again</button>
              </p>
            )}
          </>
        )}
      </div>
    </li>
  )
}

export default memo(DeviceRow)
