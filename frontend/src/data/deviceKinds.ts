// Every type of device the Network page knows, as in backend/app/network_types.py.

import {
  Blocks, Cast, Cctv, BellRing, CircleHelp, Gamepad2, HardDrive, Laptop, Lightbulb, Lock, Plug, Printer, Repeat,
  Router, Smartphone, Speaker, Tablet, Thermometer, Tv, WashingMachine, Watch, Puzzle, type LucideIcon,
} from 'lucide-react'

export interface DeviceKind {
  label: string
  Icon: LucideIcon
}

export const KINDS: Record<string, DeviceKind> = {
  router: { label: 'Router', Icon: Router },
  extender: { label: 'Wi-Fi extender', Icon: Repeat },
  computer: { label: 'Computer', Icon: Laptop },
  phone: { label: 'Phone', Icon: Smartphone },
  tablet: { label: 'Tablet', Icon: Tablet },
  watch: { label: 'Watch', Icon: Watch },
  tv: { label: 'TV', Icon: Tv },
  streaming: { label: 'Streaming box', Icon: Cast },
  speaker: { label: 'Speaker', Icon: Speaker },
  camera: { label: 'Camera', Icon: Cctv },
  doorbell: { label: 'Doorbell', Icon: BellRing },
  printer: { label: 'Printer', Icon: Printer },
  console: { label: 'Game console', Icon: Gamepad2 },
  plug: { label: 'Smart plug', Icon: Plug },
  light: { label: 'Light', Icon: Lightbulb },
  hub: { label: 'Smart home hub', Icon: Blocks },
  lock: { label: 'Smart lock', Icon: Lock },
  thermostat: { label: 'Thermostat', Icon: Thermometer },
  appliance: { label: 'Appliance', Icon: WashingMachine },
  storage: { label: 'Storage device', Icon: HardDrive },
  other: { label: 'Something else', Icon: Puzzle },
  unknown: { label: 'Unknown', Icon: CircleHelp },
}

export const kindOf = (kind: string) => KINDS[kind] ?? KINDS.unknown

/** "Camera" when it said so itself, "Probably a camera" when it's a guess. */
export function kindText(kind: string, sure: boolean) {
  if (kind === 'unknown') return 'We don’t know what it is'
  if (kind === 'other') return null // its name says as much
  const { label } = kindOf(kind)
  if (sure) return label
  const word = /^(TV|Wi-Fi)/.test(label) ? label : label.toLowerCase()
  return `Probably ${/^[aeiou]/.test(word) ? 'an' : 'a'} ${word}`
}
