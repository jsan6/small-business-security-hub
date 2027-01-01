import { useEffect, useId, useRef, useState } from 'react'
import { Check, Laptop, Minus } from 'lucide-react'

import { apiErrorMessage, createPairingCode, type InstallCommand } from '../../services/api'
import { getNewMacCommand, getTurnOnCommand, type NetworkMac } from '../../services/network'
import { NETWORK_WORDS } from '../../data/networkWords'
import { useWorkspace } from '../../workspace'
import CopyButton from '../CopyButton'
import { FormError } from '../auth/fields'
import { card, heading, primaryButton, secondaryButton, selectClass } from './ui'

function MacChoice({ macs, value, onChange, label }: {
  macs: NetworkMac[]
  value: number
  onChange: (id: number) => void
  label: string
}) {
  const id = useId()
  if (macs.length < 2) return null
  return (
    <div className="mt-4">
      <label htmlFor={id} className="mb-1 block text-sm font-medium text-slate-200">{label}</label>
      <select id={id} value={value} onChange={(event) => onChange(Number(event.target.value))} className={selectClass}>
        {macs.map((mac) => <option key={mac.device_id} value={mac.device_id}>{mac.name}</option>)}
      </select>
    </div>
  )
}

/** The command to paste, once it's ready. */
function Command({ answer }: { answer: { command?: InstallCommand; error?: string } | null }) {
  if (answer?.error) return <FormError message={answer.error} />
  if (!answer?.command) return <p role="status" className="mt-2 text-sm text-slate-400">Preparing the command…</p>
  return (
    <div className="mt-2 rounded-lg border border-slate-700 bg-slate-950 p-3">
      <CopyButton text={answer.command.command} label="Copy command" />
      <code className="mt-3 block max-h-32 overflow-y-auto break-all font-mono text-xs text-cyan-100" tabIndex={0} aria-label="The command">
        {answer.command.command}
      </code>
    </div>
  )
}

/** The steps to turn scanning on, on a Mac. `mac`: one that's paired already, or null for a new one. */
export function TurnOnSteps({ mac }: { mac: NetworkMac | null }) {
  const [answer, setAnswer] = useState<{ for: number | null; command?: InstallCommand; error?: string } | null>(null)
  const deviceId = mac?.device_id ?? null
  const host = window.location.hostname
  const insecure = window.location.protocol === 'http:' && !['localhost', '127.0.0.1', '[::1]'].includes(host)

  useEffect(() => {
    let current = true
    const server = window.location.origin
    const made = deviceId === null
      ? createPairingCode().then((pairing) => getNewMacCommand(pairing.code, server))
      : getTurnOnCommand(deviceId, server)
    made.then(
      (command) => current && setAnswer({ for: deviceId, command }),
      (problem) => current && setAnswer({ for: deviceId, error: apiErrorMessage(problem, 'The command couldn’t be made. Reload the page to try again.') }),
    )
    return () => {
      current = false
    }
  }, [deviceId])

  return (
    <>
      {insecure && (
        <p role="alert" className="mt-4 rounded-lg border border-amber-400/40 bg-amber-500/10 p-3 text-sm text-amber-100">
          This page is open over http://, so the Mac will refuse to send anything here. Open Security Hub over
          https://, or on the Mac that runs it, first.
        </p>
      )}
      <ol className="mt-4 list-decimal space-y-4 pl-5 text-sm text-slate-200 marker:text-slate-400">
        <li>
          On <strong className="text-white">{mac ? mac.name : 'your Mac'}</strong>, open Terminal. It’s in Applications,
          then Utilities.
        </li>
        <li>
          Copy this command, paste it in Terminal, and press Return.
          <Command answer={answer?.for === deviceId ? answer : null} />
          <p className="mt-2 text-xs text-slate-400">
            {mac
              ? 'It updates the checker if needed, keeps the pairing, and lets this Mac scan. It also sends the daily security report.'
              : 'It downloads the checker from this Security Hub, pairs your Mac, and lets it scan. It also sends a daily security report. The command works once, for 15 minutes.'}{' '}
            No administrator password is needed.
          </p>
        </li>
        <li>
          If your Mac asks whether <strong className="text-white">Python</strong> may find devices on your local network,
          click <strong className="text-white">Allow</strong>. It may ask during the first scan instead. That’s the checker.
        </li>
        <li>Come back here. This page goes on by itself.</li>
      </ol>
      <p role="status" className="mt-4 text-sm text-slate-400">Waiting for {mac ? mac.name : 'your Mac'}…</p>
    </>
  )
}

/** No Mac can scan yet. */
function GetMacReady({ macs, windows, onAddByHand }: { macs: NetworkMac[]; windows: number; onAddByHand: () => void }) {
  const { named } = useWorkspace()
  const [chosen, setChosen] = useState<number | null>(macs[0]?.device_id ?? null)
  const [adding, setAdding] = useState(false)
  const mac = macs.find((item) => item.device_id === chosen) ?? null

  return (
    <section aria-labelledby="network-mac" className={card}>
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Step 1 of 3</p>
      <h2 id="network-mac" className={`mt-1 ${heading}`}>{mac ? 'Let your Mac look around' : 'You need a Mac for this'}</h2>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
        A web page can’t see what’s on your network, but a small checker on your own Mac can. It only looks. It can’t
        get into your other devices, change them, or see what’s on them.
      </p>

      {mac && !adding ? (
        <>
          <MacChoice macs={macs} value={mac.device_id} onChange={setChosen} label="Which Mac is usually there?" />
          <TurnOnSteps key={mac.device_id} mac={mac} />
        </>
      ) : adding ? (
        <TurnOnSteps mac={null} />
      ) : (
        <>
          {windows > 0 && (
            <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-300">
              Your Windows {windows === 1 ? 'PC' : 'PCs'} can’t do this yet. It’s planned.
            </p>
          )}
          <div className="mt-4 flex flex-wrap gap-3">
            <button type="button" onClick={() => setAdding(true)} className={primaryButton}>
              <Laptop size={16} aria-hidden="true" /> I have a Mac
            </button>
            <button type="button" onClick={onAddByHand} className={secondaryButton}>Add devices by hand</button>
          </div>
          <p className="mt-3 text-sm text-slate-400">
            {named('No Mac? You can still list your devices by hand, and check phones on the Devices page.')}
          </p>
        </>
      )}
    </section>
  )
}

const DOES = [
  'Sends a tiny, empty message to each address on your network, and sees who’s there.',
  'Asks devices what they are, and reads the short description some of them offer, such as “I’m a printer”.',
  'Remembers this network, and never scans any other.',
]
const DOESNT = [
  'Read what anyone does online.',
  'Try passwords, or sign in to anything.',
  'Change or block anything.',
]

function Consent({ macs, onAgree, busy }: { macs: NetworkMac[]; onAgree: (deviceId: number) => void; busy: boolean }) {
  const words = NETWORK_WORDS[useWorkspace().profile]
  const [chosen, setChosen] = useState(macs[0].device_id)
  const [ticked, setTicked] = useState(false)
  const [error, setError] = useState('')
  const boxRef = useRef<HTMLInputElement>(null)
  const mac = macs.find((item) => item.device_id === chosen) ?? macs[0]

  function agree() {
    if (!ticked) {
      setError('Tick the box first, to say that this is your network.')
      boxRef.current?.focus()
      return
    }
    onAgree(mac.device_id)
  }

  return (
    <section aria-labelledby="network-consent" className={card}>
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Step 2 of 3</p>
      <h2 id="network-consent" tabIndex={-1} className={`mt-1 ${heading}`}>Is this your network?</h2>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
        <strong className="font-semibold text-white">{mac.name}</strong> is ready. Make sure it’s on {words.yours} right
        now, because that’s the network it will remember.
      </p>
      <MacChoice macs={macs} value={mac.device_id} onChange={setChosen} label="Which Mac should scan?" />

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-4">
          <h3 className="text-sm font-semibold text-white">What a scan does</h3>
          <ul className="mt-2 space-y-2 text-sm text-slate-300">
            {DOES.map((line) => (
              <li key={line} className="flex gap-2">
                <Check size={16} className="mt-0.5 shrink-0 text-emerald-400" aria-hidden="true" />
                {line}
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-4">
          <h3 className="text-sm font-semibold text-white">What it never does</h3>
          <ul className="mt-2 space-y-2 text-sm text-slate-300">
            {DOESNT.map((line) => (
              <li key={line} className="flex gap-2">
                <Minus size={16} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" />
                {line}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <p className="mt-4 max-w-2xl text-sm leading-6 text-slate-300">
        After this, it scans again every 6 hours when the Mac is awake and there. The list shows the devices of everyone
        on this network, so tell {words.others}. Only owners of this workspace can see it, and you can turn it off at any time.
      </p>

      <label className="mt-4 flex max-w-2xl items-start gap-3 text-sm text-slate-100">
        <input
          ref={boxRef}
          type="checkbox"
          checked={ticked}
          onChange={(event) => {
            setTicked(event.target.checked)
            setError('')
          }}
          aria-describedby="network-consent-note"
          className="mt-0.5 h-5 w-5 shrink-0 accent-cyan-500"
        />
        <span>
          This network is mine, or I’m allowed to scan it.
          <span id="network-consent-note" className="block text-slate-400">
            Only scan a network you own or are allowed to scan. Your answer is kept in the audit log.
          </span>
        </span>
      </label>
      <div className="mt-3"><FormError message={error} /></div>
      <button type="button" onClick={agree} disabled={busy} className={`mt-3 ${primaryButton}`}>
        {busy ? 'Starting…' : `This is ${words.mine}`}
      </button>
    </section>
  )
}

/** Everything before the first scan. */
export default function Start({ macs, windows, busy, onAgree, onAddByHand }: {
  macs: NetworkMac[]
  windows: number
  busy: boolean
  onAgree: (deviceId: number) => void
  onAddByHand: () => void
}) {
  const ready = macs.filter((mac) => mac.on)
  const isReady = ready.length > 0
  const wasReady = useRef(isReady)

  // The page went on by itself: take a keyboard or screen reader along.
  useEffect(() => {
    if (isReady && !wasReady.current) document.getElementById('network-consent')?.focus()
    wasReady.current = isReady
  }, [isReady])

  return isReady
    ? <Consent macs={ready} onAgree={onAgree} busy={busy} />
    : <GetMacReady macs={macs} windows={windows} onAddByHand={onAddByHand} />
}
