import { useState } from 'react'

import { addDevices, type Answer, type NetworkDevice, type NetworkPerson } from '../../services/network'
import FindOut from './FindOut'
import DeviceRow from './DeviceRow'
import { byName, card, focusSoon, heading, linkButton, linked, listClass, plural, primaryButton, secondaryButton, type Actions } from './ui'

type OnAnswer = (devices: NetworkDevice[], answer: Answer | null) => void

/** What we know something about first. */
function byInterest(a: NetworkDevice, b: NetworkDevice) {
  const rank = (device: NetworkDevice) => (device.name ? 0 : device.kind !== 'unknown' ? 1 : 2)
  return rank(a) - rank(b) || a.id - b.id
}

interface Lists {
  waiting: NetworkDevice[]
  devices: NetworkDevice[]
  people: NetworkPerson[]
  actions: Actions
  onAnswer: OnAnswer
}

/** Cameras and doorbells get a question of their own: one that isn't yours matters most. */
export function Cameras({ waiting, devices, people, actions, onAnswer }: Lists) {
  return (
    <section aria-labelledby="network-cameras" className={`${card} border-cyan-800`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="network-cameras" tabIndex={-1} className={heading}>
            Do you recognize {waiting.length === 1 ? 'this camera' : `all of these ${waiting.length} cameras`}?
          </h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
            Check these first, because a camera sees into your home or office. This list can miss some: a camera that doesn’t say what it
            is shows up as an unknown device, and one with its own mobile connection doesn’t show up at all.
          </p>
        </div>
        {waiting.length > 1 && (
          <button type="button" onClick={() => onAnswer(waiting, 'mine')} className={secondaryButton}>Yes, all {waiting.length} are mine</button>
        )}
      </div>
      <ul className={`mt-4 ${listClass}`}>
        {waiting.map((device) => <DeviceRow key={device.id} device={device} devices={devices} people={people} actions={actions} onAnswer={onAnswer} sayAway />)}
      </ul>
    </section>
  )
}

/** "Do you recognize these devices?" One by one, or several at once. */
export function ToLookAt({ waiting, devices, people, actions, onAnswer, others, onGuide }: Lists & {
  onGuide?: () => void
  /** There's a question about cameras above this one. */
  others: boolean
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
            Do you recognize {waiting.length === 1 ? `this ${others ? 'other ' : ''}device` : `these ${waiting.length} ${others ? 'other ' : ''}devices`}?
          </h2>
          <p className="mt-1 text-sm text-slate-400">Strange names are normal. A TV or a plug often calls itself something odd.</p>
        </div>
        {waiting.length > 1 && !several && (
          <button type="button" onClick={() => setSeveral(true)} className={secondaryButton}>Choose several</button>
        )}
      </div>
      <FindOut unknown={waiting.filter((device) => device.kind === 'unknown' && !device.unreadable)} onGuide={onGuide} />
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
      <ul className={listClass}>
        {sorted.map((device) => (
          <DeviceRow
            key={device.id}
            device={device}
            devices={devices}
            people={people}
            actions={actions}
            onAnswer={onAnswer}
            chosen={picked.has(device.id)}
            onChoose={several ? pick : undefined}
            sayAway
          />
        ))}
      </ul>
    </section>
  )
}

/** One part of the list, with its own heading. Nothing if it's empty. */
export function Group({ id, title, note, onGuide, devices, all, people, actions, onAnswer }: {
  id: string
  title: string
  note?: string
  onGuide?: () => void
  devices: NetworkDevice[]
  all: NetworkDevice[]
  people: NetworkPerson[]
  actions: Actions
  onAnswer: OnAnswer
}) {
  if (!devices.length) return null
  return (
    <section aria-labelledby={id}>
      <div className="mb-3">
        <h2 id={id} tabIndex={-1} className={heading}>{title} ({devices.length})</h2>
        {note && <p className="mt-1 max-w-2xl text-sm text-slate-400">{note}</p>}
        {onGuide && <button type="button" onClick={onGuide} className={`mt-2 ${linkButton}`}>Find out which is which, step by step</button>}
      </div>
      <ul className={listClass}>
        {[...devices].sort(byName)
          .map((device) => <DeviceRow key={device.id} device={device} devices={all} people={people} actions={actions} onAnswer={onAnswer} sayAway />)}
      </ul>
    </section>
  )
}
