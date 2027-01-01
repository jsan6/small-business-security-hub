import type { NetworkDevice, NetworkPerson } from '../services/network'
import { kindOf } from '../data/deviceKinds'

/** Only with a dot: the "7" in "camera 7" is in most addresses. A whole one is that device, not .10 to .19 as well. */
const atAddress = (device: NetworkDevice, word: string) =>
  /^\d+(\.\d+){3}$/.test(word) ? device.addresses.includes(word) : word.includes('.') && device.addresses.some((address) => address.includes(word))
const plain = (text: string) => text.toLowerCase().replace(/[’']/g, '')
/** Routers write hardware addresses with colons, dashes or nothing. */
const joined = (text: string) => plain(text).replace(/[:-]/g, '')

/** The devices with every word of what was typed in their name, maker, model, type, person or address. */
export function matching(devices: NetworkDevice[], typed: string, people: NetworkPerson[]) {
  const words = plain(typed).split(/\s+/).filter(Boolean)
  if (!words.length) return devices
  return devices.filter((device) => {
    const whose = people.find((person) => person.kind === device.whose?.kind && person.id === device.whose.id)
    const said = [
      device.called, ...device.announced_names, device.maker, device.model, kindOf(device.kind).label, whose?.name,
    ].filter(Boolean).map((text) => plain(text!))
    return words.every((word) =>
      said.some((text) => text.includes(word)) || atAddress(device, word) || (joined(word).length >= 4 && joined(device.hardware ?? '').includes(joined(word))))
  })
}
