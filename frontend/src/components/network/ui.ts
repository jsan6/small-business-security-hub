// Shared looks and small helpers for the Network page.

import type { AssetPayload } from '../../services/api'
import type { NetworkDevice, NetworkPage } from '../../services/network'

export const card = 'rounded-xl border border-slate-800 bg-[#0d1524] p-5'
export const primaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-60'
export const secondaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-slate-600 px-3 py-2 text-sm font-medium text-slate-100 hover:border-cyan-400 disabled:opacity-60'
export const linkButton = 'text-sm font-medium text-cyan-300 hover:underline disabled:opacity-60'
export const selectClass = 'max-w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-sm text-slate-100'
export const listClass = 'divide-y divide-slate-800 overflow-hidden rounded-xl border border-slate-800 bg-[#0d1524]'
export const heading = 'text-lg font-semibold text-white focus:outline-none'

export function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

/** The day only: when exactly someone's phone was here is nobody's business. */
export function day(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'long' })
}

/** By name, the way people count: "Camera 2" before "Camera 10". */
export const byName = (a: NetworkDevice, b: NetworkDevice) => a.called.localeCompare(b.called, undefined, { numeric: true }) || a.id - b.id

const FOCUS_WITHIN_MS = 2000

/**
 * Move focus once the page has changed, so a keyboard or screen reader isn't left on a button that's gone.
 * The first of these that's there; on a slow device it can take a moment, so it keeps looking for the best one,
 * unless the person has gone somewhere themselves.
 */
export function focusSoon(...ids: (string | undefined)[]) {
  const wanted = ids.filter((id) => id !== undefined)
  const end = Date.now() + FOCUS_WITHIN_MS
  let last = document.activeElement
  const look = () => {
    if (document.activeElement !== last && document.activeElement !== document.body) return
    const found = wanted.map((id) => document.getElementById(id)).find(Boolean)
    if (found) {
      found.focus()
      last = found
    }
    if (found?.id !== wanted[0] && Date.now() < end) window.setTimeout(look, 50)
  }
  window.setTimeout(look, 0)
}

/** Opens the Asset Inventory form, filled in. `saved` gets the new entry's number. */
export type AddAsset = (fill?: Partial<AssetPayload>, saved?: (assetId: number) => Promise<void>) => void

export interface Actions {
  /** Do something that answers with the whole page. False if it failed; the page then says why. */
  change: (work: () => Promise<NetworkPage>, failed: string) => Promise<NetworkPage | null>
  say: (text: string, more?: { undo?: () => void; add?: NetworkDevice }) => void
  addAsset: (device: NetworkDevice) => void
  /** Open the steps under one device. One at a time; null closes them. */
  protect: (id: number | null) => void
  /** "Just bought it?": five steps to set it up safely. */
  setUp: (device: NetworkDevice) => void
  /** Everything about one device, on a page of its own. */
  passport: (id: number) => void
}

export const isCamera = (device: NetworkDevice) => device.kind === 'camera' || device.kind === 'doorbell'

export const linked = (device: NetworkDevice) => device.asset ?? device.computer ?? device.phone
