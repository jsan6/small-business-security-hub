import { useId, useState, type FormEvent } from 'react'

import { addName, giveDevices, type NetworkDevice, type NetworkPerson, type Whose as Owner } from '../../services/network'
import { focusSoon, linkButton, secondaryButton, selectClass, type Actions } from './ui'

const valueOf = (whose: Owner | null) => (whose ? `${whose.kind}:${whose.id}` : '')

/** "Whose is it?": someone who signs in here, or a simple name. Always optional. */
export default function Whose({ device, people, actions, inRow = false }: {
  device: NetworkDevice
  people: NetworkPerson[]
  actions: Actions
  /** Next to the device's name, where the label is only for screen readers. */
  inRow?: boolean
}) {
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const selectId = useId()
  const nameId = useId()

  async function give(value: string) {
    const [kind, id] = value.split(':')
    const whose = value ? { kind: kind as Owner['kind'], id: Number(id) } : null
    const saved = await actions.change(() => giveDevices([device.id], whose), 'That couldn’t be saved. Try again.')
    const person = people.find((item) => valueOf(item) === value)
    if (saved) actions.say(person ? `${device.called}: ${person.name ?? 'saved'}.` : `${device.called}: nobody in particular.`)
    // In the list by person it has moved to another part.
    if (saved && inRow) focusSoon(`device-${device.id}`)
  }

  async function add(event: FormEvent) {
    event.preventDefault()
    const typed = name.trim()
    if (!typed) return
    const saved = await actions.change(() => addName(typed, [device.id]), 'That name couldn’t be saved. Try again.')
    if (!saved) return
    setAdding(false)
    setName('')
    actions.say(`${device.called}: ${typed}.`)
    focusSoon(inRow ? `device-${device.id}` : selectId)
  }

  if (adding) {
    return (
      <form onSubmit={(event) => void add(event)}>
        <label htmlFor={nameId} className="mb-1 block text-sm font-medium text-slate-200">A name, like “Kids” or “Guests”</label>
        <div className="flex flex-wrap items-center gap-2">
          <input
            id={nameId}
            value={name}
            maxLength={80}
            onChange={(event) => setName(event.target.value)}
            className="w-40 min-w-0 rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          />
          <button type="submit" className={secondaryButton}>Save</button>
          <button
            type="button"
            className={linkButton}
            onClick={() => {
              setAdding(false)
              focusSoon(selectId)
            }}
          >
            Cancel
          </button>
        </div>
      </form>
    )
  }

  return (
    <div>
      <label htmlFor={selectId} className={inRow ? 'sr-only' : 'mb-1 block text-sm font-medium text-slate-200'}>
        Whose is {inRow ? device.called : 'it'}?
      </label>
      <select
        id={selectId}
        value={valueOf(device.whose)}
        onChange={(event) => {
          if (event.target.value !== 'new') return void give(event.target.value)
          setAdding(true)
          focusSoon(nameId)
        }}
        className={`${inRow ? 'max-w-48' : 'w-full'} ${selectClass}`}
      >
        <option value="">Nobody in particular</option>
        {people.map((person) => (
          <option key={valueOf(person)} value={valueOf(person)}>{person.name ?? 'A name that can’t be read'}</option>
        ))}
        <option value="new">Someone else…</option>
      </select>
    </div>
  )
}
