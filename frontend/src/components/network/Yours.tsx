import { useId, useState, type FormEvent, type ReactNode } from 'react'

import { removeName, renameName, type Answer, type NetworkDevice, type NetworkPerson } from '../../services/network'
import { KINDS } from '../../data/deviceKinds'
import DeviceRow from './DeviceRow'
import { byName, focusSoon, heading, linkButton, listClass, plural, secondaryButton, type Actions } from './ui'

const VIEWS = [['all', 'All'], ['person', 'By person'], ['type', 'By type'], ['connection', 'By connection']] as const
type View = (typeof VIEWS)[number][0]

interface Part {
  id: string
  title: string
  note?: string
  devices: NetworkDevice[]
  /** A simple name, that can be changed. */
  name?: NetworkPerson
}

function byPerson(devices: NetworkDevice[], people: NetworkPerson[]): Part[] {
  const of = (person: NetworkPerson | null) => devices.filter((device) =>
    person ? device.whose?.kind === person.kind && device.whose.id === person.id : !device.whose)
  return [
    ...people.map((person) => ({
      id: `${person.kind}-${person.id}`, title: person.name ?? 'A name that can’t be read', devices: of(person),
      name: person.kind === 'name' ? person : undefined,
    })).filter((part) => part.devices.length || part.name),
    { id: 'nobody', title: 'Nobody in particular', note: 'Choose whose it is, if that helps you. Things everyone uses can stay here.', devices: of(null) },
  ].filter((part) => part.devices.length || part.id !== 'nobody')
}

function byType(devices: NetworkDevice[]): Part[] {
  return Object.entries(KINDS)
    .map(([kind, { label }]) => ({ id: kind, title: label, devices: devices.filter((device) => (device.kind in KINDS ? device.kind : 'unknown') === kind) }))
    .filter((part) => part.devices.length)
}

/** Only what's behind an extender can be told apart: everything else looks the same from the Mac. */
function byConnection(devices: NetworkDevice[], all: NetworkDevice[]): Part[] {
  const through = [...new Set(devices.map((device) => device.through).filter((address) => address !== null))]
  const extenders = through.map((address, at) => {
    const extender = all.find((item) => item.hardware === address)
    return {
      id: `through-${at}`, title: `Through ${extender?.called ?? 'a Wi-Fi extender'}`,
      note: 'Changing your Wi-Fi password? This has its own network, so change it there too.',
      devices: devices.filter((device) => device.through === address),
    }
  })
  const rest = devices.filter((device) => !device.through)
  return [
    ...extenders,
    { id: 'direct', title: extenders.length ? 'Everything else' : 'Your router', note: extenders.length
      ? 'Most likely connected to your router itself. Some extenders and mesh systems don’t show what’s behind them.'
      : 'We didn’t see an extender. Everything looks connected to your router itself, but some extenders and mesh systems don’t show what’s behind them.', devices: rest },
  ].filter((part) => part.devices.length)
}

/** Change or take away a simple name. */
function NameActions({ person, count, actions }: { person: NetworkPerson; count: number; actions: Actions }) {
  const [doing, setDoing] = useState<'rename' | 'remove' | null>(null)
  const [name, setName] = useState(person.name ?? '')
  const id = useId()
  const called = person.name ?? 'this name'

  async function rename(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return
    if (await actions.change(() => renameName(person.id, name.trim()), 'That name couldn’t be saved. Try again.')) {
      setDoing(null)
      actions.say(`Now called ${name.trim()}.`)
      focusSoon(`part-name-${person.id}`)
    }
  }

  async function remove() {
    if (await actions.change(() => removeName(person.id), 'It couldn’t be removed. Try again.')) {
      actions.say(`${called} is off the list.${count ? ' The devices are still here.' : ''}`)
      focusSoon('network-yours')
    }
  }

  if (doing === 'rename') {
    return (
      <form onSubmit={(event) => void rename(event)} className="flex flex-wrap items-center gap-2">
        <label htmlFor={id} className="sr-only">New name for {called}</label>
        <input id={id} value={name} maxLength={80} onChange={(event) => setName(event.target.value)} className="w-40 rounded-lg border border-slate-600 bg-slate-950 px-3 py-1.5 text-sm text-slate-100" />
        <button type="submit" className={secondaryButton}>Save</button>
        <button type="button" className={linkButton} onClick={() => setDoing(null)}>Cancel</button>
      </form>
    )
  }
  if (doing === 'remove') {
    return (
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-slate-300">
        Remove {called}? {count > 0 && `${plural(count, 'device')} will belong to nobody in particular.`}
        <button type="button" id={id} className={secondaryButton} onClick={() => void remove()}>Remove</button>
        <button type="button" className={linkButton} onClick={() => setDoing(null)}>Cancel</button>
      </p>
    )
  }
  const start = (what: 'rename' | 'remove') => () => {
    setDoing(what)
    focusSoon(id)
  }
  return (
    <span className="flex gap-4">
      <button type="button" aria-label={`Rename ${called}`} className={linkButton} onClick={start('rename')}>Rename</button>
      <button type="button" aria-label={`Remove ${called}`} className={linkButton} onClick={start('remove')}>Remove</button>
    </span>
  )
}

/** The devices you recognized: all of them, or by person, type or what they're connected to. */
export default function Yours({ here, away, all, people, actions, onAnswer, protecting, searching }: {
  here: NetworkDevice[]
  away: NetworkDevice[]
  all: NetworkDevice[]
  people: NetworkPerson[]
  actions: Actions
  onAnswer: (devices: NetworkDevice[], answer: Answer | null) => void
  /** The device whose steps are open. */
  protecting: number | null
  /** What was typed to find it may be about something that isn't here now: show those too. */
  searching: boolean
}) {
  const [chosenView, setView] = useState<View>('all')
  // In the list by person there's no room for the steps.
  const view = protecting !== null && chosenView === 'person' ? 'all' : chosenView
  const [openAway, setOpenAway] = useState(false)
  const showAway = openAway || searching
  const name = useId()
  // Someone's phone is still theirs when it's out of the house.
  const both = [...here, ...away]
  if (!both.length) return null

  const rows = (devices: NetworkDevice[]): ReactNode => (
    <ul className={listClass}>
      {[...devices].sort((a, b) => Number(b.is_router) - Number(a.is_router) || byName(a, b))
        .map((device) => (
          <DeviceRow key={device.id} device={device} devices={all} people={people} actions={actions} onAnswer={onAnswer} giving={view === 'person'} protecting={protecting === device.id} sayAway={view !== 'all'} />
        ))}
    </ul>
  )
  const parts = view === 'person' ? byPerson(both, people) : view === 'type' ? byType(both) : view === 'connection' ? byConnection(both, all) : []

  return (
    <section aria-labelledby="network-yours">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 id="network-yours" tabIndex={-1} className={heading}>Yours ({view === 'all' ? here.length : both.length})</h2>
        <fieldset className="flex flex-wrap rounded-lg border border-slate-700 p-0.5">
          <legend className="sr-only">Show your devices</legend>
          {VIEWS.map(([key, label]) => (
            <label
              key={key}
              className="cursor-pointer rounded-md px-3 py-1.5 text-sm text-slate-300 hover:text-white has-[:checked]:bg-slate-700 has-[:checked]:text-white has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-sky-400"
            >
              <input type="radio" name={name} value={key} checked={view === key} onChange={() => {
                if (key === 'person') actions.protect(null)
                setView(key)
              }} className="sr-only" />
              {label}
            </label>
          ))}
        </fieldset>
      </div>
      {view === 'all' ? (
        <>
          {here.length > 0 && rows(here)}
          {away.length > 0 && (
            <div className={here.length ? 'mt-6' : ''}>
              <h3 id="network-away" className={`mb-3 ${heading}`}>
                <button type="button" aria-expanded={showAway} onClick={() => setOpenAway(!openAway)} className="text-left hover:underline">
                  Yours, but not here now ({away.length})
                </button>
              </h3>
              {showAway && (
                <>
                  <p className="mb-3 max-w-2xl text-sm text-slate-400">Asleep, switched off or out of the house. What isn’t seen for 90 days is removed.</p>
                  {rows(away)}
                </>
              )}
            </div>
          )}
        </>
      ) : (
        <div className="space-y-6">
          {parts.map((part) => (
            <div key={part.id}>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                <h3 id={`part-${part.id}`} tabIndex={-1} className="font-semibold text-slate-100 focus:outline-none">{part.title} ({part.devices.length})</h3>
                {part.name && <NameActions key={part.name.name} person={part.name} count={part.devices.length} actions={actions} />}
              </div>
              {part.note && <p className="mb-2 max-w-2xl text-sm text-slate-400">{part.note}</p>}
              {part.devices.length > 0 ? rows(part.devices) : <p className="text-sm text-slate-400">Nothing yet.</p>}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
