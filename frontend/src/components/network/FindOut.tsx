import { linkButton, secondaryButton } from './ui'
import type { NetworkDevice } from '../../services/network'

/** For a device that says nothing about itself: how a person can find out what it is. Nothing here touches the network. */
export default function FindOut({ unknown, onGuide }: {
  unknown: NetworkDevice[]
  /** Turn one off and see what went away, one step at a time. Undefined while that's open already. */
  onGuide?: () => void
}) {
  const hidden = unknown.some((device) => device.through)
  return (
    <div className="mb-3 space-y-2">
      {onGuide && <button type="button" onClick={onGuide} className={secondaryButton}>Find out which is which, step by step</button>}
      {unknown.length > 0 && <details className="text-sm text-slate-300">
        <summary className={`w-fit cursor-pointer ${linkButton}`}>How do I find out what an unknown device is?</summary>
        <p className="mt-2 max-w-2xl leading-6">Many devices don’t say what they are, so unknown is normal. Three ways to find out, the easiest first:</p>
        <ol className="mt-2 max-w-2xl list-decimal space-y-2 pl-5 leading-6 marker:text-slate-400">
          <li>
            <strong className="text-white">Compare the address.</strong> On a phone, tablet, TV or printer, open its Wi-Fi or network
            settings and look for “IP address”. Then find the same numbers in this list.
          </li>
          <li>
            <strong className="text-white">Look in your router’s list.</strong> It sometimes knows a name that we don’t.
            {hidden && ' Some of these are behind a Wi-Fi extender, so look in its own app too.'}
          </li>
          <li>
            <strong className="text-white">Switch one off.</strong> Pick something that can be off for a while, not an alarm or a medical
            device. Unplug it, wait five minutes and choose Scan now. The one that then says “Not here now” is probably it. A phone
            or computer that fell asleep can say so too, so plug it in again and scan once more to be sure.
          </li>
        </ol>
        <p className="mt-2 max-w-2xl leading-6">Found it? Give it a name under Details, so you’ll know it next time.</p>
      </details>}
    </div>
  )
}
