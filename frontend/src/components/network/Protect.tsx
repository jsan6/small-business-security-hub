import { useEffect, useId, useState } from 'react'

import {
  addMobileDevice, apiErrorMessage, createPairingCode, getDevices, getMobileChecks, getMobileDevices,
  type Device, type MobileCheckDefinition, type MobileDevice, type MobileKind, type PairingCode,
} from '../../services/api'
import { changeDevice, type NetworkDevice } from '../../services/network'
import { nextFor, stepsDone, stepWords, type Next } from '../../data/networkSteps'
import { FormError } from '../auth/fields'
import { PairingPanel } from '../Devices'
import { CheckWalkthrough } from '../Phones'
import { StepList } from './RouterCard'
import Steps from './Steps'
import { focusSoon, linkButton, primaryButton, secondaryButton, selectClass, type Actions } from './ui'
import { useWorkspace } from '../../workspace'

const LOOK_AGAIN_MS = 4000

interface PanelProps {
  device: NetworkDevice
  devices: NetworkDevice[]
  actions: Actions
}

/** Something on the Devices page that's this same device. */
function AlreadyThere({ label, items, onChoose }: { label: string; items: { id: number; name: string }[]; onChoose: (id: number) => void }) {
  const id = useId()
  if (!items.length) return null
  return (
    <div className="mt-4">
      <label htmlFor={id} className="mb-1 block text-sm text-slate-300">{label}</label>
      <select id={id} value="" onChange={(event) => onChoose(Number(event.target.value))} className={selectClass}>
        <option value="" disabled>Choose which one</option>
        {items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </div>
  )
}

function ComputerPanel({ device, devices, actions }: PanelProps) {
  const [before, setBefore] = useState<Device[] | null>(null)
  const [paired, setPaired] = useState<Device | null>(null)
  const [pairing, setPairing] = useState<PairingCode | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    getDevices().then((list) => current && setBefore(list), (problem) => current && setError(apiErrorMessage(problem, 'Your computers couldn’t be loaded.')))
    return () => {
      current = false
    }
  }, [])

  // While the command is on the screen: has a new computer shown up?
  useEffect(() => {
    if (!pairing || !before || paired) return
    const timer = window.setInterval(() => {
      getDevices().then((list) => {
        const added = list.find((item) => !before.some((known) => known.id === item.id))
        if (added) setPaired(added)
      }, () => undefined) // it asks again in a moment
    }, LOOK_AGAIN_MS)
    return () => window.clearInterval(timer)
  }, [pairing, before, paired])

  async function link(computer: { id: number; name: string }) {
    const page = await actions.change(() => changeDevice(device.id, { computer_id: computer.id }), 'That couldn’t be saved. Try again.')
    if (page) {
      actions.say(`Linked to ${computer.name} on your Devices page.`)
      focusSoon(`device-${device.id}`)
    }
  }

  async function start() {
    setError('')
    try {
      setPairing(await createPairingCode())
    } catch (problem) {
      setError(apiErrorMessage(problem, 'The command couldn’t be made. Try again.'))
    }
  }

  const free = (before ?? []).filter((item) => !devices.some((other) => other.computer?.id === item.id))
  return (
    <>
      <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
        The checker looks at this computer’s own settings every day, such as updates, the firewall and disk encryption, and
        tells you what to fix. You need to be at the computer. It works on a Mac or a Windows PC.
      </p>
      <FormError message={error} />
      {pairing ? (
        <div className="mt-4">
          {paired && (
            <div className="mb-3 flex flex-wrap items-center gap-3 rounded-lg border border-cyan-800/60 bg-cyan-500/5 p-3 text-sm text-slate-200">
              <p role="status">Is {paired.name} this device?</p>
              <button type="button" onClick={() => void link(paired)} className={primaryButton}>Yes, link them</button>
            </div>
          )}
          <PairingPanel pairing={pairing} paired={paired} onClose={() => setPairing(null)} />
        </div>
      ) : (
        <>
          <button type="button" onClick={() => void start()} disabled={!before} className={`mt-3 ${primaryButton}`}>Show me the command</button>
          <AlreadyThere label="Does it have the checker already?" items={free} onChoose={(id) => void link(free.find((item) => item.id === id)!)} />
        </>
      )}
    </>
  )
}

function guessPhone(device: NetworkDevice): MobileKind | '' {
  const words = [device.called, device.model, device.maker, ...device.announced_names].join(' ')
  if (/ipad/i.test(words)) return 'ipad'
  if (/iphone/i.test(words)) return 'iphone'
  return /android|galaxy|pixel/i.test(words) ? 'android' : ''
}

function PhonePanel({ device, devices, actions }: PanelProps) {
  const { named } = useWorkspace()
  const [kind, setKind] = useState<MobileKind | ''>(() => guessPhone(device))
  const [phones, setPhones] = useState<MobileDevice[]>([])
  const [added, setAdded] = useState<MobileDevice | null>(null)
  const [checking, setChecking] = useState<{ phone: MobileDevice; checks: MobileCheckDefinition[] } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const id = useId()

  useEffect(() => {
    let current = true
    // Only for the list to choose from: without it, the check still works.
    getMobileDevices().then((list) => current && setPhones(list), () => undefined)
    return () => {
      current = false
    }
  }, [])

  async function link(phone: { id: number; name: string }) {
    const page = await actions.change(() => changeDevice(device.id, { phone_id: phone.id }), 'That couldn’t be saved. Try again.')
    if (page) {
      actions.say(`Linked to ${phone.name} on your Devices page.`)
      focusSoon(`device-${device.id}`)
    }
  }

  async function start() {
    if (!kind) {
      setError('Choose what it is first.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const checks = (await getMobileChecks())[kind]
      // Tried before, and only the last part failed? Then it's added already.
      const phone = added?.kind === kind ? added
        : await addMobileDevice({ name: device.called, kind, owner_user_id: device.whose?.kind === 'member' ? device.whose.id : null })
      setAdded(phone)
      setChecking({ phone, checks })
    } catch (problem) {
      setError(apiErrorMessage(problem, 'The check couldn’t be started. Try again.'))
    }
    setBusy(false)
  }

  const free = phones.filter((phone) => phone.id !== added?.id && !devices.some((other) => other.phone?.id === phone.id))
  return (
    <>
      <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
        A few questions about its settings, such as the screen lock and updates, with where to find each one. It takes about 5
        minutes, with the {device.kind === 'tablet' ? 'tablet' : 'phone'} in your hand.
      </p>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor={id} className="mb-1 block text-sm text-slate-300">What is it?</label>
          <select id={id} value={kind} onChange={(event) => setKind(event.target.value as MobileKind)} className={selectClass}>
            <option value="" disabled>Choose</option>
            <option value="iphone">iPhone</option>
            <option value="ipad">iPad</option>
            <option value="android">Android</option>
          </select>
        </div>
        <button type="button" onClick={() => void start()} disabled={busy} className={primaryButton}>{busy ? 'Starting…' : 'Start the check'}</button>
      </div>
      <FormError message={error} />
      <AlreadyThere label={named('Is it on your Devices page already?')} items={free} onChoose={(chosen) => void link(free.find((item) => item.id === chosen)!)} />
      {checking && (
        <CheckWalkthrough
          device={checking.phone}
          checks={checking.checks}
          onClose={() => {
            setChecking(null)
            void link(checking.phone)
          }}
          onSaved={(saved) => {
            setChecking(null)
            void link(saved).then(() => actions.say(
              `Check saved for ${saved.name}: ${saved.latest_check?.done ?? 0} of ${checking.checks.length} done. The rest is on your Devices page.`))
          }}
        />
      )}
    </>
  )
}

const TITLES: Record<Next, string> = { checker: 'Install the checker on it', phone: 'Run the phone check', checklist: 'Protect it' }

export function ProtectButton({ device, open, controls, onClick }: { device: NetworkDevice; open: boolean; controls: string; onClick: () => void }) {
  const next = nextFor(device)
  if (!next) return null
  const done = stepsDone(device)
  const all = next === 'checklist' && done === device.checklist.length
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls={controls}
      aria-label={`${TITLES[next]}: ${device.called}`}
      onClick={onClick}
      className={all ? linkButton : secondaryButton}
    >
      {all ? `All ${done} steps done` : next === 'checklist' && done ? `${done} of ${device.checklist.length} steps done` : TITLES[next]}
    </button>
  )
}

/** What opens under a device: the one thing to do next, and how. */
export default function Protect({ device, devices, actions, onClose, onDoors }: PanelProps & { onClose: () => void; onDoors: () => void }) {
  const next = nextFor(device)
  const headingId = `protect-${device.id}`
  if (!next) return null
  const all = next === 'checklist' && stepsDone(device) === device.checklist.length
  const steps = device.checklist.flatMap((key) => {
    const words = stepWords(device.kind, key)
    return words ? [{ key, title: words.title, why: words.why, body: <StepList steps={words.how} /> }] : []
  })
  return (
    <div className="mt-4 border-t border-slate-800 pt-4">
      <div className="flex items-start justify-between gap-3">
        <h4 id={headingId} tabIndex={-1} className="font-semibold text-white focus:outline-none">{all ? 'All steps done' : TITLES[next]}</h4>
        <button type="button" onClick={onClose} className={linkButton}>Close</button>
      </div>
      {next === 'checker' && <ComputerPanel device={device} devices={devices} actions={actions} />}
      {next === 'phone' && <PhonePanel device={device} devices={devices} actions={actions} />}
      {next === 'checklist' && (
        <>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
            {all ? 'These are the steps that help most for this type of device. Look at updates again now and then.'
              : `${steps.length} short steps. You do them on the device or in its app; Security Hub only shows the way.`}
          </p>
          <Steps device={device} steps={steps} actions={actions} headingId={headingId} />
          {device.doors && !device.doors.cannot && !device.doors.found && (
            <button type="button" onClick={onDoors} className={`mt-4 ${linkButton}`}>Also: check which doors are open on it</button>
          )}
        </>
      )}
    </div>
  )
}
