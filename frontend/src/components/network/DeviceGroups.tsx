import { useState } from 'react'

import { addDevices, type Answer, type NetworkDevice } from '../../services/network'
import DeviceRow from './DeviceRow'
import { focusSoon, heading, linkButton, linked, plural, primaryButton, secondaryButton, type Actions } from './ui'

type OnAnswer = (devices: NetworkDevice[], answer: Answer | null) => void

const list = 'divide-y divide-slate-800 overflow-hidden rounded-xl border border-slate-800 bg-[#0d1524]'

/** Cameras first, then what we know something about, then the rest. */
function byInterest(a: NetworkDevice, b: NetworkDevice) {
  const rank = (device: NetworkDevice) =>
    ['camera', 'doorbell'].includes(device.kind) ? 0 : device.name ? 1 : device.kind !== 'unknown' ? 2 : 3
  return rank(a) - rank(b) || a.id - b.id
}

/** "Do you recognize these devices?" One by one, or several at once. */
export function ToLookAt({ waiting, devices, actions, onAnswer }: {
  waiting: NetworkDevice[]
  devices: NetworkDevice[]
  actions: Actions
  onAnswer: OnAnswer
}) {
  const [several, setSeveral] = useState(false)
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState(false)
  const sorted = [...waiting].sort(byInterest)
  const chosen = sorted.filter((device) => picked.has(device.id))

  function pick(id: number) {
    const next = new Set(picked)
    if (!next.delete(id)) next.add(id)
    setPicked(next)
  }

  function stop() {
    setSeveral(false)
    setPicked(new Set())
    focusSoon('network-questions', 'network-heading')
  }

  async function add() {
    setBusy(true)
    const ids = chosen.map((device) => device.id)
    const page = await actions.change(() => addDevices(ids), 'They couldn’t be added. Try again.')
    setBusy(false)
    if (!page) return
    const left = page.devices.filter((device) => ids.includes(device.id) && !linked(device)).length
    actions.say(
      left === 0
        ? `${plural(ids.length, 'device')} marked as yours and in Asset Inventory.`
        : `All ${ids.length} are marked as yours. ${left} ${left === 1 ? 'isn’t' : 'aren’t'} in Asset Inventory yet, because we know too little or something with the same name is there. Add ${left === 1 ? 'it' : 'them'} one by one below.`,
    )
    stop()
  }

  return (
    <section aria-labelledby="network-questions">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="network-questions" tabIndex={-1} className={heading}>
            Do you recognize {waiting.length === 1 ? 'this device' : `these ${waiting.length} devices`}?
          </h2>
          <p className="mt-1 text-sm text-slate-400">Strange names are normal. A TV or a plug often calls itself something odd.</p>
        </div>
        {waiting.length > 1 && !several && (
          <button type="button" onClick={() => setSeveral(true)} className={secondaryButton}>Choose several</button>
        )}
      </div>
      {several && (
        <div className="sticky top-2 z-10 mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-cyan-800 bg-[#0d1524] p-3">
          <p role="status" className="text-sm text-slate-200">{chosen.length} chosen</p>
          <button
            type="button"
            onClick={() => setPicked(new Set(chosen.length === sorted.length ? [] : sorted.map((device) => device.id)))}
            className={linkButton}
          >
            {chosen.length === sorted.length ? 'Choose none' : `Choose all ${sorted.length}`}
          </button>
          <div className="flex flex-wrap gap-2 sm:ml-auto">
            <button
              type="button"
              disabled={!chosen.length || busy}
              onClick={() => {
                onAnswer(chosen, 'mine')
                stop()
              }}
              className={primaryButton}
            >
              These are all mine
            </button>
            <button type="button" disabled={!chosen.length || busy} onClick={() => void add()} className={secondaryButton}>
              {busy ? 'Adding…' : 'Mine, and add to my devices'}
            </button>
            <button type="button" onClick={stop} className={linkButton}>Cancel</button>
          </div>
        </div>
      )}
      <ul className={list}>
        {sorted.map((device) => (
          <DeviceRow
            key={device.id}
            device={device}
            devices={devices}
            actions={actions}
            onAnswer={onAnswer}
            chosen={picked.has(device.id)}
            onChoose={several ? pick : undefined}
          />
        ))}
      </ul>
    </section>
  )
}

/** One part of the list, with its own heading. Nothing if it's empty. */
export function Group({ id, title, note, devices, all, actions, onAnswer, folded = false }: {
  id: string
  title: string
  note?: string
  devices: NetworkDevice[]
  all: NetworkDevice[]
  actions: Actions
  onAnswer: OnAnswer
  folded?: boolean
}) {
  const [open, setOpen] = useState(!folded)
  if (!devices.length) return null
  return (
    <section aria-labelledby={id}>
      <div className="mb-3">
        <h2 id={id} tabIndex={-1} className={heading}>
          {folded ? (
            <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="text-left hover:underline">
              {title} ({devices.length})
            </button>
          ) : `${title} (${devices.length})`}
        </h2>
        {note && <p className="mt-1 max-w-2xl text-sm text-slate-400">{note}</p>}
      </div>
      {open && (
        <ul className={list}>
          {[...devices].sort((a, b) => Number(b.is_router) - Number(a.is_router) || a.called.localeCompare(b.called) || a.id - b.id)
            .map((device) => <DeviceRow key={device.id} device={device} devices={all} actions={actions} onAnswer={onAnswer} />)}
        </ul>
      )}
    </section>
  )
}
