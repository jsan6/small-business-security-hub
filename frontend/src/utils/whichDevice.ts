// "Which device is this?": turn one thing off, scan again, and see what went away.
// Nothing here is sent anywhere. What's kept is device numbers, in this browser tab only.

interface Device {
  id: number
  kind: string
  here: boolean
  is_router: boolean
  computer: { id: number } | null
}

interface Scan {
  id: number
  state: string
}

/** What's needed of the Network page's data (services/network.ts). */
interface Page<D extends Device> {
  agreed_at: string | null
  device_id: number | null
  devices: D[]
  scan: Scan | null
  last_done: Scan | null
}

export interface Hunt {
  /** Whose network this is about: when scanning was agreed to. Another workspace has another one. */
  network: string
  startedAt: number
  /** off: turn something off and scan. on: turn it on again and scan, to see what comes back. */
  stage: 'off' | 'on'
  /** The devices it can be: everything that was there at the start, and later only what went away. */
  among: number[]
  /** The scan that will tell. Null: it isn't asked for yet. */
  scan: number | null
}

export type Found<D extends Device> =
  | { state: 'ask' | 'looking' | 'failed' }
  /** `went`: what changed the way it should. `carried`: how many phones and the like did too. */
  | { state: 'seen'; went: D[]; carried: number }

/** What people carry is only counted: naming it would say who just left. (As in backend/app/network_types.py, but for
 *  an unknown device: finding out which one that is, is what someone asked for here.) */
const CARRIED = ['phone', 'tablet', 'watch', 'computer']

const TOO_OLD_MS = 12 * 60 * 60 * 1000

/** Turning these off would stop the scan itself. */
const needed = (device: Device, page: Page<Device>) => device.is_router || (device.computer !== null && device.computer.id === page.device_id)

export function startHunt(page: Page<Device>, now: number): Hunt {
  return {
    network: page.agreed_at ?? '', startedAt: now, stage: 'off', scan: null,
    among: page.devices.filter((device) => device.here && !needed(device, page)).map((device) => device.id),
  }
}

/** Is this still about the network on the page? After half a day too much has come and gone by itself. */
export const stillGoing = (hunt: Hunt, page: Page<Device>, now: number) =>
  Boolean(page.agreed_at && page.last_done) && hunt.network === page.agreed_at && now - hunt.startedAt < TOO_OLD_MS

export function result<D extends Device>(hunt: Hunt, page: Page<D>): Found<D> {
  if (hunt.scan === null) return { state: 'ask' }
  if (!page.last_done || page.last_done.id < hunt.scan) {
    return { state: page.scan?.state === 'problem' && page.scan.id >= hunt.scan ? 'failed' : 'looking' }
  }
  const among = page.devices.filter((device) => hunt.among.includes(device.id) && !needed(device, page))
  const changed = among.filter((device) => device.here === (hunt.stage === 'on'))
  const named = changed.filter((device) => !CARRIED.includes(device.kind))
  return { state: 'seen', went: named, carried: changed.length - named.length }
}

const KEY = 'securityHub.network.which'

export function savedHunt(): Hunt | null {
  try {
    const hunt = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Hunt | null
    return hunt && Array.isArray(hunt.among) && (hunt.stage === 'off' || hunt.stage === 'on') ? hunt : null
  } catch {
    return null
  }
}

export function saveHunt(hunt: Hunt | null) {
  try {
    if (hunt) sessionStorage.setItem(KEY, JSON.stringify(hunt))
    else sessionStorage.removeItem(KEY)
  } catch {
    // Then a reload starts over.
  }
}
