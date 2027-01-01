import { useLayoutEffect, useRef, useState } from 'react'

import type { NetworkDevice, NetworkPage } from '../../services/network'
import { kindOf } from '../../data/deviceKinds'
import { result, type Hunt } from '../../utils/whichDevice'
import { card, heading, linkButton, primaryButton, secondaryButton } from './ui'
import { useWait } from './useWait'

const text = 'mt-2 max-w-2xl text-sm leading-6 text-slate-300'

function NameIt({ device, busy, onSave }: { device: NetworkDevice; busy: boolean; onSave: (name: string) => void }) {
  const [name, setName] = useState(device.named_by_you ? device.name ?? '' : '')
  return (
    <form
      className="mt-4 flex max-w-xl flex-wrap items-end gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        if (name.trim()) onSave(name.trim())
      }}
    >
      <label className="min-w-0 flex-1 basis-56 text-sm font-medium text-slate-200">
        What did you turn off?
        <input
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={100}
          required
          placeholder="Living room lamp"
          className="mt-1 w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
        />
      </label>
      <button type="submit" disabled={busy || !name.trim()} className={primaryButton}>It’s mine, save the name</button>
    </form>
  )
}

/** "Which device is this?", one step at a time. */
export default function WhichDevice({ hunt, page, receivedAt, busy, onScan, onStage, onAgain, onName, onStop }: {
  hunt: Hunt
  page: NetworkPage
  receivedAt: number
  busy: boolean
  /** Ask for the scan that will tell. */
  onScan: () => void
  /** Turn it on again, and see which of these comes back. */
  onStage: (among: number[]) => void
  onAgain: () => void
  onName: (device: NetworkDevice, name: string) => void
  onStop: () => void
}) {
  const wait = useWait(page, receivedAt)
  const title = useRef<HTMLHeadingElement>(null)
  const found = result(hunt, page)
  const scanning = page.scan?.state === 'waiting' || page.scan?.state === 'running'
  const mac = page.macs.find((item) => item.device_id === page.device_id)
  const on = hunt.stage === 'on'

  // Each step takes a keyboard or screen reader to its heading. Not the moment the page opens.
  const step = `${hunt.startedAt} ${hunt.stage} ${found.state}`
  const last = useRef(step)
  useLayoutEffect(() => {
    if (last.current !== step) title.current?.focus()
    last.current = step
  }, [step])

  const h2 = (words: string) => <h2 id="which-heading" ref={title} tabIndex={-1} className={heading}>{words}</h2>

  const scanButton = (words: string) => (
    <div className="mt-4">
      <button type="button" onClick={onScan} disabled={busy || scanning || wait > 0 || !mac?.on} className={primaryButton}>{words}</button>
      {!mac?.on ? <p className="mt-2 text-sm text-slate-400">Your Mac can’t scan right now. See above.</p>
        : scanning ? <p className="mt-2 text-sm text-slate-400">Another scan is still going. Wait until it’s done.</p>
          : wait > 0 && (
            <p className="mt-2 text-sm text-slate-400">
              You can scan again in {wait > 60 ? `${Math.ceil(wait / 60)} minutes` : 'a minute'}. {on ? 'Time for it to start up.' : 'Leave it off until then.'}
            </p>
          )}
    </div>
  )

  const carried = (count: number) => count > 0 && (
    <p className={text}>
      {count === 1 ? 'A phone, tablet, watch or computer' : `${count} phones, tablets, watches or computers`} {on ? 'came back' : 'went quiet'} too. We don’t say which, because
      that shows who’s out. {!on && 'Is that what you turned off? Then look for its address instead, in its own Wi-Fi settings.'}
    </p>
  )

  function body() {
    if (found.state === 'ask' && !on) {
      return (
        <>
          {h2('Unplug or turn off one device, then scan again')}
          <ol className="mt-3 max-w-2xl list-decimal space-y-2 pl-5 text-sm leading-6 text-slate-200 marker:text-slate-400">
            <li>Pick one thing you can see, like a lamp, a TV or a speaker. <strong className="text-white">Not</strong> an alarm, a medical device, your router, a Wi-Fi extender or {mac?.name ?? 'the Mac that scans'}.</li>
            <li>Unplug it, or turn it all the way off. Standby isn’t off.</li>
            <li>Leave it off, and scan. We’ll tell you what went away.</li>
          </ol>
          {scanButton('It’s off. Scan again')}
        </>
      )
    }
    if (found.state === 'ask') {
      return (
        <>
          {h2('Now turn it on again')}
          <p className={text}>Give it a few minutes to start up, then scan. The one that comes back is the one you turned off.</p>
          {scanButton('It’s on. Scan again')}
        </>
      )
    }
    if (found.state === 'looking') {
      return (
        <>
          {h2(on ? 'Looking for what came back…' : 'Looking for what went away…')}
          <p className={text}>{on ? 'Leave it on' : 'Leave it off'} until the scan is done. You can see how far it is above.</p>
        </>
      )
    }
    if (found.state === 'failed') {
      return (
        <>
          {h2('That scan didn’t work')}
          <p className={text}>What went wrong is above. {on ? 'Leave the device on' : 'Leave the device off'}, and try once more.</p>
          {scanButton('Scan again')}
        </>
      )
    }
    if (found.state !== 'seen') return null
    const { went } = found
    if (went.length === 1) {
      const [device] = went
      const { Icon, label } = kindOf(device.kind)
      return (
        <>
          {h2(on ? 'This one came back' : 'This one went away')}
          <p className="mt-3 flex items-center gap-3 text-sm text-slate-200">
            <Icon size={20} className="shrink-0 text-cyan-300" aria-hidden="true" />
            <span className="min-w-0">
              <strong className="text-white">{device.called}</strong>
              <span className="block text-slate-400">{[label, device.maker, device.addresses[0]].filter(Boolean).join(' · ')}</span>
            </span>
          </p>
          <p className={text}>
            {on ? 'So this is very likely the one you turned off.'
              : 'So this is probably the one you turned off. Devices also go quiet by themselves, so turn it on and scan once more if you want to be surer.'}
          </p>
          {!on && carried(found.carried)}
          <NameIt key={device.id} device={device} busy={busy} onSave={(name) => onName(device, name)} />
          {!on && <button type="button" onClick={() => onStage([device.id])} className={`mt-4 ${linkButton}`}>Check it: turn it on and scan once more</button>}
        </>
      )
    }
    if (went.length > 1) {
      return (
        <>
          {h2(on ? `${went.length} devices came back` : `${went.length} devices went away`)}
          <ul className="mt-3 max-w-2xl list-disc space-y-1 pl-5 text-sm leading-6 text-slate-200">
            {went.map((device) => <li key={device.id}>{device.called}{device.addresses[0] && <span className="text-slate-400"> · {device.addresses[0]}</span>}</li>)}
          </ul>
          <p className={text}>
            {on ? 'Still more than one, so we can’t tell which it is. Try again, when less is being turned on and off.'
              : 'Some went quiet by themselves. Turn yours on again and scan once more: the one that comes back is it.'}
          </p>
          {carried(found.carried)}
          <div className="mt-4">
            {on ? <button type="button" onClick={onAgain} className={secondaryButton}>Start over</button>
              : <button type="button" onClick={() => onStage(went.map((device) => device.id))} className={primaryButton}>Next: turn it on again</button>}
          </div>
        </>
      )
    }
    return (
      <>
        {h2(on ? 'It isn’t back yet' : 'Nothing we can point to went away')}
        <p className={text}>
          {on ? 'Some devices take a few minutes to start. Check that it’s on, and scan once more.'
            : 'Maybe it runs on a battery, it isn’t on this Wi-Fi, or it talks to a hub and not to your network. Then a scan can’t see it. Was it really off, not on standby?'}
        </p>
        {!on && carried(found.carried)}
        {scanButton('Scan once more')}
        <button type="button" onClick={onAgain} className={`mt-4 ${linkButton}`}>{on ? 'Start over' : 'Try another device'}</button>
      </>
    )
  }

  return (
    <section aria-labelledby="which-heading" className={`${card} border-cyan-800`}>
      <p className="mb-1 text-sm font-medium text-cyan-300">Which device is this?</p>
      {body()}
      <div className="mt-5 border-t border-slate-800 pt-3">
        <button type="button" onClick={onStop} className="text-sm text-slate-400 hover:text-white">Stop looking</button>
      </div>
    </section>
  )
}
