// The questions about your network, and comparing the answers with what a scan found.

import type { NetworkDevice } from '../services/network'

/** Kinds to choose from. `found`: which types on the list count as one. */
export const OWNED: { key: string; label: string; one: string; found: string[] }[] = [
  { key: 'phone', label: 'Phones', one: 'a phone', found: ['phone'] },
  { key: 'computer', label: 'Computers', one: 'a computer', found: ['computer'] },
  { key: 'tablet', label: 'Tablets', one: 'a tablet', found: ['tablet'] },
  { key: 'tv', label: 'Smart TV or streaming box', one: 'a smart TV', found: ['tv', 'streaming'] },
  { key: 'camera', label: 'Cameras or a video doorbell', one: 'a camera or doorbell', found: ['camera', 'doorbell'] },
  { key: 'speaker', label: 'Smart speakers', one: 'a smart speaker', found: ['speaker'] },
  { key: 'console', label: 'Game console', one: 'a game console', found: ['console'] },
  { key: 'plug', label: 'Smart plugs or bulbs', one: 'a smart plug or bulb', found: ['plug', 'light', 'hub'] },
  { key: 'printer', label: 'Printer', one: 'a printer', found: ['printer'] },
  { key: 'other', label: 'Something else', one: '', found: [] },
]

/** What to try for a kind that didn't show up. */
const TRY: Record<string, string> = {
  phone: 'Unlock it, check that it’s on Wi-Fi and not on mobile data, and scan again.',
  computer: 'Wake it up and scan again. If it’s connected with a VPN, turn that off first.',
  tablet: 'Unlock it and scan again.',
  tv: 'Turn it on and scan again. In standby many TVs leave the network.',
  camera: 'Battery cameras sleep until something moves. Open its app to wake it, then scan again. Some cameras talk to their own hub instead.',
  speaker: 'Play something on it and scan again.',
  console: 'Turn it on and scan again.',
  plug: 'Many plugs and bulbs talk to a hub, not to your Wi-Fi. Then only the hub is on the list.',
  printer: 'Turn it on, wait a minute, and scan again. A printer on a USB cable isn’t on your network.',
}

export interface Missing {
  key: string
  text: string
  hint: string
}

/** Kinds you said you have that aren't on the list. */
export function missingKinds(said: string[] | null | undefined, devices: NetworkDevice[]): Missing[] {
  const seen = new Set(devices.map((device) => device.kind))
  return OWNED.filter((kind) => said?.includes(kind.key) && kind.found.length > 0 && !kind.found.some((one) => seen.has(one)))
    .map((kind) => ({ key: kind.key, text: `You said you have ${kind.one}, but we didn’t see one.`, hint: TRY[kind.key] }))
}
