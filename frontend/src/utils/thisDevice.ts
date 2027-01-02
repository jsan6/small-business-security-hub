// What someone is holding, as far as the browser says. Only for which button comes first: they can always choose another.
import type { MobileKind } from '../services/api'

export type ThisDevice = MobileKind | 'mac' | 'windows' | null

export function thisDevice({ userAgent, maxTouchPoints }: Pick<Navigator, 'userAgent' | 'maxTouchPoints'> = navigator): ThisDevice {
  if (/iPhone|iPod/.test(userAgent)) return 'iphone'
  // An iPad says it's a Mac. No Mac has a touch screen.
  if (/iPad/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1)) return 'ipad'
  if (/Android/.test(userAgent)) return 'android'
  if (/Macintosh/.test(userAgent)) return 'mac'
  return /Windows NT/.test(userAgent) ? 'windows' : null
}

export const isHandheld = (device: ThisDevice): device is MobileKind => device === 'iphone' || device === 'ipad' || device === 'android'
export const CALLED: Record<Exclude<ThisDevice, null>, string> = {
  iphone: 'iPhone', ipad: 'iPad', android: 'Android phone or tablet', mac: 'Mac', windows: 'PC',
}

/** What the Device checks page should start with, when someone comes from a button that names it. */
export type DeviceStart = 'this-phone' | 'phone' | 'computer'
