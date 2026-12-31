import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Radar } from 'lucide-react'

import type { NetworkMac, NetworkPage } from '../../services/network'
import { NETWORK_WORDS, scanProblem } from '../../data/networkWords'
import { ago } from '../../utils/dates'
import { useWorkspace } from '../../workspace'
import { TurnOnSteps } from './Start'
import { card, heading, plural, primaryButton, secondaryButton, selectClass } from './ui'

const CHECKS_IN_EVERY_S = 120

/** Counts up each second while it's needed. */
function useNow(on: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!on) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [on])
  return now
}

function inAbout(seconds: number) {
  if (seconds > 75) return 'in about 2 minutes'
  if (seconds > 40) return 'in about a minute'
  if (seconds > 15) return 'in about half a minute'
  return 'any moment now'
}

/** Where to give the checker permission, on the Mac. */
export function PermissionSteps() {
  return (
    <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-sm leading-6 text-slate-200 marker:text-slate-400">
      <li>On your Mac, open the Apple menu, then System Settings.</li>
      <li>Choose Privacy &amp; Security, then Local Network.</li>
      <li>Find <strong className="text-white">Python</strong> and turn it on. That’s what the checker runs in.</li>
      <li>Come back here and choose Scan now.</li>
    </ol>
  )
}

function Moving() {
  return (
    <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-slate-800" aria-hidden="true">
      <div className="h-full w-1/3 rounded-full bg-cyan-400 motion-safe:animate-pulse motion-reduce:opacity-60" />
    </div>
  )
}

function Waiting({ mac }: { mac: NetworkMac | null }) {
  const now = useNow(true)
  const name = mac?.name ?? 'your Mac'
  if (mac && !mac.listening) {
    return (
      <>
        <h2 className={heading}>Wake up {name}</h2>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
          It hasn’t been in touch {mac.checked_in_at ? `since ${ago(mac.checked_in_at)}` : 'yet'}, so it’s probably asleep or closed.
          Open it and leave it open. The scan starts by itself within 2 minutes.
        </p>
        <Moving />
      </>
    )
  }
  const due = mac?.checked_in_at ? CHECKS_IN_EVERY_S - (now - new Date(mac.checked_in_at).getTime()) / 1000 : CHECKS_IN_EVERY_S
  return (
    <>
      <h2 className={heading}>Waiting for {name}</h2>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
        It asks every 2 minutes whether there’s something to do, so the scan starts {inAbout(due)}. Leave it open, on your network.
      </p>
      <Moving />
    </>
  )
}

function Running({ page, mac }: { page: NetworkPage; mac: NetworkMac | null }) {
  if (page.scan?.problem === 'asking') {
    return (
      <>
        <h2 className={heading}>Click Allow on {mac?.name ?? 'your Mac'}</h2>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
          It’s asking: “Python would like to find devices on your local network.” That’s the checker. Without a yes it
          can’t see anything. Don’t see the question? Give it permission here:
        </p>
        <PermissionSteps />
        <Moving />
      </>
    )
  }
  const found = page.scan?.found ?? 0
  return (
    <>
      <h2 className={heading}>{found ? `${plural(found, 'device')} so far` : 'Looking around…'}</h2>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
        {found
          ? 'Now asking each one what it is. This takes about half a minute.'
          : 'Seeing who’s there. The first devices show up in a few seconds.'}
      </p>
      <Moving />
    </>
  )
}

function Done({ page, mac }: { page: NetworkPage; mac: NetworkMac | null }) {
  const here = page.devices.filter((device) => device.here)
  const toLookAt = page.devices.filter((device) => device.ask).length
  const scan = page.last_done
  const others = here.filter((device) => !device.is_router && device.computer?.id !== page.device_id)
  return (
    <>
      <h2 className={heading}>
        {plural(here.length, 'device')}.{' '}
        {toLookAt ? `${toLookAt} you haven’t looked at yet.` : 'You’ve looked at all of them.'}
      </h2>
      <p className="mt-1 text-sm text-slate-400">
        Scanned {scan?.finished_at ? ago(scan.finished_at) : 'earlier'}{mac && <> by {mac.name}</>}.
      </p>
      {others.length === 0 && (
        <div className="mt-3 max-w-2xl rounded-lg border border-slate-700 bg-slate-950/50 p-4 text-sm leading-6 text-slate-300">
          <p className="font-medium text-white">Nothing else answered. That’s unusual, and there are two common reasons:</p>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            <li>Your Mac is on a guest network. Those keep devices apart. Connect it to your main Wi-Fi and scan again.</li>
            <li>Your router keeps devices apart. Look for a setting like “client isolation” or “AP isolation”.</li>
          </ul>
        </div>
      )}
    </>
  )
}

/** What the scan is doing, or how the last one went, with Scan now. */
export default function ScanStatus({ page, receivedAt, onScan, onChooseMac, busy }: {
  page: NetworkPage
  /** When this page's data came in, for counting down from there. */
  receivedAt: number
  onScan: (thisIsHome: boolean) => void
  onChooseMac: (deviceId: number) => void
  busy: boolean
}) {
  const words = NETWORK_WORDS[useWorkspace().profile]
  const mac = page.macs.find((item) => item.device_id === page.device_id) ?? null
  const scan = page.scan
  const scanning = scan?.state === 'waiting' || scan?.state === 'running'
  const now = useNow(page.ask_again_in > 0)
  const wait = Math.max(0, page.ask_again_in - Math.max(0, now - receivedAt) / 1000)
  const problem = scan?.state === 'problem' ? scanProblem(scan.problem, words.yours) : null
  const canScan = mac !== null && mac.on && !scanning

  // What a screen reader hears. Not every second: only when something changed.
  const spoken = scan?.state === 'waiting' ? 'Waiting for your Mac.'
    : scan?.problem === 'asking' ? 'Your Mac is asking for permission. Click Allow on it.'
      : scan?.state === 'running' ? (scan.found ? `${plural(scan.found, 'device')} found so far.` : 'Scanning.')
        : problem ? problem.title
          : page.last_done ? `Scan finished. ${plural(page.devices.filter((device) => device.here).length, 'device')}.` : ''

  return (
    <section aria-label="Scan" className={card}>
      <p role="status" className="sr-only">{spoken}</p>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
        <span className={`hidden h-10 w-10 shrink-0 items-center justify-center rounded-xl sm:flex ${
          problem ? 'bg-amber-500/10 text-amber-300' : scanning ? 'bg-cyan-500/10 text-cyan-300' : 'bg-emerald-500/10 text-emerald-300'}`}
        >
          {problem ? <AlertTriangle size={20} aria-hidden="true" />
            : scanning ? <Radar size={20} className="motion-safe:animate-pulse" aria-hidden="true" />
              : <CheckCircle2 size={20} aria-hidden="true" />}
        </span>
        <div className="min-w-0 flex-1">
          {scan?.state === 'waiting' && <Waiting mac={mac} />}
          {scan?.state === 'running' && <Running page={page} mac={mac} />}
          {problem && (
            <>
              <h2 className={heading}>{problem.title}</h2>
              {problem.what && <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">{problem.what}</p>}
              {scan?.problem === 'no_permission' && <PermissionSteps />}
              {scan?.problem === 'not_home' && (
                <div className="mt-3 max-w-2xl rounded-lg border border-slate-700 bg-slate-950/50 p-4 text-sm leading-6 text-slate-300">
                  <p>
                    <strong className="text-white">Is it there right now?</strong> A new router or an extender can look like
                    another network. Then tell it that this one is yours too.
                  </p>
                  <button type="button" onClick={() => onScan(true)} disabled={busy || wait > 0 || !mac?.on} className={`mt-3 ${secondaryButton}`}>
                    My Mac is on {words.yours}
                  </button>
                </div>
              )}
              {page.last_done && page.last_done.finished_at && (
                <p className="mt-2 text-sm text-slate-400">What’s below is from the scan {ago(page.last_done.finished_at)}.</p>
              )}
            </>
          )}
          {!scanning && !problem && page.last_done && <Done page={page} mac={mac} />}
          {!scanning && !problem && !page.last_done && <h2 className={heading}>Ready for the first scan</h2>}

          {mac === null && (
            <div className="mt-4 text-sm text-slate-300">
              <p>The Mac that did the scanning isn’t paired any more.</p>
              {page.macs.length > 0 ? (
                <label className="mt-2 block">
                  <span className="mb-1 block font-medium text-slate-200">Choose another one</span>
                  <select defaultValue="" onChange={(event) => onChooseMac(Number(event.target.value))} className={selectClass}>
                    <option value="" disabled>Choose a Mac</option>
                    {page.macs.map((item) => <option key={item.device_id} value={item.device_id}>{item.name}</option>)}
                  </select>
                </label>
              ) : <TurnOnSteps mac={null} />}
            </div>
          )}
          {mac && !mac.on && (
            <div className="mt-4 rounded-lg border border-slate-700 bg-slate-950/50 p-4">
              <h3 className="text-sm font-semibold text-white">{mac.name} can’t scan yet</h3>
              <TurnOnSteps mac={mac} />
            </div>
          )}
        </div>
        {canScan && (
          <div className="shrink-0 sm:text-right">
            <button type="button" onClick={() => onScan(false)} disabled={busy || wait > 0} className={primaryButton}>
              Scan now
            </button>
            {wait > 0 && (
              <p className="mt-1 text-xs text-slate-400">Again in {wait > 60 ? `${Math.ceil(wait / 60)} minutes` : 'a minute'}</p>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
