import { useState } from 'react'
import { CheckCircle2, CircleAlert, Info } from 'lucide-react'

import { allowDoors, checkDoors, type NetworkDevice, type OpenDoor } from '../../services/network'
import { CANNOT, DOOR_PROBLEMS, DOORS } from '../../data/networkDoors'
import { StepList } from './RouterCard'
import { day, focusSoon, linkButton, plural, primaryButton, secondaryButton, type Actions } from './ui'
import { useWorkspace } from '../../workspace'

const inProgress = (device: NetworkDevice) => device.doors?.state === 'waiting' || device.doors?.state === 'running'

/** Under a device's name: only when a check found something to close. */
export function DoorsNote({ device, onShow }: { device: NetworkDevice; onShow: () => void }) {
  const found = device.doors?.found
  if (!found?.to_close.length) return null
  const id = `doors-note-${device.id}`
  return (
    <section aria-labelledby={id} className="mt-3 rounded-lg border border-amber-700/50 bg-amber-500/5 p-3 text-sm leading-6 text-slate-200 md:ml-[3.25rem]">
      <h4 id={id} tabIndex={-1} className="flex items-start gap-2 font-medium text-white focus:outline-none">
        <CircleAlert size={16} className="mt-1 shrink-0 text-amber-300" aria-hidden="true" />
        {found.to_close.length === 1 ? 'A door is open that’s better closed' : `${found.to_close.length} doors are open that are better closed`}
      </h4>
      <p className="mt-1">{found.to_close.map((door) => DOORS[door].title).join(', ')}.</p>
      <button type="button" onClick={onShow} className={`mt-2 ${secondaryButton}`}>What it is, and how to close it</button>
    </section>
  )
}

const BADGES = {
  allowed: { text: 'Open on purpose', style: 'text-slate-300' },
  risky: { text: 'Better closed', style: 'text-amber-300' },
  look: { text: 'Often normal', style: 'text-slate-300' },
  expected: { text: 'Normal for this type of device', style: 'text-emerald-300' },
}

function Door({ item, onPurpose }: { item: OpenDoor; onPurpose: (yes: boolean) => void }) {
  const words = DOORS[item.door]
  const badge = BADGES[item.allowed ? 'allowed' : item.level]
  return (
    <li className="py-3 first:pt-0">
      <p className="flex flex-wrap items-baseline justify-between gap-x-4">
        <span className="font-medium text-white">{words.title}</span>
        <span className={badge.style}>{badge.text}</span>
      </p>
      <p className="mt-1 max-w-2xl text-slate-300">
        {item.level === 'expected' ? 'This is how it does its job on your network. A good password is what matters.' : words.what}
      </p>
      <div className="mt-2 flex flex-wrap items-start gap-x-5 gap-y-2">
        {item.level !== 'expected' && !item.allowed && (
          <details className="min-w-0">
            <summary className={`cursor-pointer ${linkButton}`}>{item.level === 'risky' ? 'How to close it' : 'What you can do'}</summary>
            <div className="max-w-2xl"><StepList steps={words.close} /></div>
          </details>
        )}
        {item.level === 'risky' && (
          <button type="button" onClick={() => onPurpose(!item.allowed)} aria-label={`${item.allowed ? 'Not on purpose' : 'It’s open on purpose'}: ${words.title}`} className={linkButton}>
            {item.allowed ? 'Not on purpose after all' : 'It’s open on purpose'}
          </button>
        )}
        <span className="text-slate-400">{item.numbers.length === 1 ? 'Port' : 'Ports'} {item.numbers.join(', ')}</span>
      </div>
    </li>
  )
}

/** Which doors are open on one device: asks first, every time. */
export default function Doors({ device, actions }: { device: NetworkDevice; actions: Actions }) {
  const { named } = useWorkspace()
  const [asking, setAsking] = useState(false)
  const { doors } = device
  if (!doors) return null
  const id = `doors-${device.id}`
  const { found } = doors
  const busy = inProgress(device)

  async function check() {
    const page = await actions.change(() => checkDoors(device.id), 'The check couldn’t be started. Try again.')
    if (page) setAsking(false)
    focusSoon(id)
  }

  async function onPurpose(door: string, yes: boolean) {
    const now = found!.open.filter((item) => (item.door === door ? yes : item.allowed)).map((item) => item.door)
    const page = await actions.change(() => allowDoors(device.id, now), 'That couldn’t be saved. Try again.')
    if (page) {
      actions.say(yes ? `${DOORS[door].title}: open on purpose. It no longer counts.` : `${DOORS[door].title}: counts again.`)
      focusSoon(id)
    }
  }

  return (
    <section aria-labelledby={id} className="rounded-lg border border-slate-700 p-4 leading-6">
      <h4 id={id} tabIndex={-1} className="font-medium text-white focus:outline-none">Open doors</h4>
      <div role="status">
        {busy && (
          <p className="mt-1 text-slate-200">
            {doors.state === 'running' ? 'Your Mac is checking it now. This takes about half a minute.'
              : 'Your Mac starts within two minutes, if it’s awake and on your network.'}
          </p>
        )}
        {doors.state === 'problem' && doors.problem && (
          <p className="mt-1 text-amber-200">{DOOR_PROBLEMS[doors.problem]}</p>
        )}
      </div>
      {found && (
        <div className="mt-2">
          {!found.answered ? (
            <p className="flex max-w-2xl items-start gap-2 text-slate-200">
              <Info size={16} className="mt-1 shrink-0 text-slate-400" aria-hidden="true" />
              It didn’t answer at all. Many phones and computers do that on purpose, and a device that’s asleep does it too. So this doesn’t say whether anything is open.
            </p>
          ) : found.open.length === 0 ? (
            <p className="flex max-w-2xl items-start gap-2 text-slate-200">
              <CheckCircle2 size={16} className="mt-1 shrink-0 text-emerald-300" aria-hidden="true" />
              None of the doors on our list is open. Other doors aren’t checked, and this is how it looks from inside your network.
            </p>
          ) : (
            <ul className="divide-y divide-slate-800">
              {found.open.map((item) => <Door key={item.door} item={item} onPurpose={(yes) => void onPurpose(item.door, yes)} />)}
            </ul>
          )}
          <p className="mt-2 text-slate-400">Checked {day(found.at)}{busy ? '. The new results replace these.' : ''}</p>
        </div>
      )}
      {doors.cannot ? <p className="mt-1 max-w-2xl text-slate-300">{named(CANNOT[doors.cannot])}</p> : busy ? null : asking ? (
        <div className="mt-3">
          <p id={`${id}-ask`} tabIndex={-1} className="max-w-2xl text-slate-100 focus:outline-none">
            Some cheap devices can freeze or restart when checked. Check this device?
          </p>
          <p className="mt-1 max-w-2xl text-slate-400">
            Don’t check something you rely on right now, such as a medical device or an alarm. If it stops working, turn it off and on again.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-4">
            <button type="button" onClick={() => void check()} className={primaryButton}>Yes, check {device.called}</button>
            <button type="button" onClick={() => {
              setAsking(false)
              focusSoon(id)
            }} className={linkButton}>Not now</button>
          </div>
        </div>
      ) : (
        <>
          {!found && (
            <p className="mt-1 max-w-2xl text-slate-300">
              A “door” is where a device waits for others to connect. Some are better closed, such as old kinds of remote sign-in.
              Your Mac can try a short list on this one device. It never signs in and sends nothing through a door.
            </p>
          )}
          {doors.again_in > 0
            ? <p className="mt-1 text-slate-400">You can check it again in {plural(Math.ceil(doors.again_in / 60), 'minute')}.</p>
            : (
              <button type="button" onClick={() => {
                setAsking(true)
                focusSoon(`${id}-ask`)
              }} className={`mt-3 ${secondaryButton}`}>{found ? 'Check again' : 'Check which doors are open'}</button>
            )}
        </>
      )}
    </section>
  )
}
