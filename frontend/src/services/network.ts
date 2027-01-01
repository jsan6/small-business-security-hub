// The Network page's API (backend/app/network_api.py). Owners only.
// Every change answers with the whole page, so what's shown is what's saved.

import { api, type InstallCommand } from './api'

export type Answer = 'mine' | 'not_mine' | 'not_sure'

export type Place = 'asset' | 'computer' | 'phone'

export interface Link {
  id: number
  name: string
}

/** Someone who signs in here, or a simple name like "Kids". */
export interface Whose {
  kind: 'member' | 'name'
  id: number
}

/** `name` is null when it can't be read (the data key is missing). */
export type NetworkPerson = Whose & { name: string | null }

export interface NetworkDevice {
  id: number
  name: string | null
  /** Its name, or else something like "Arlo camera". */
  called: string
  named_by_you: boolean
  announced_names: string[]
  kind: string
  guessed_kind: string
  /** Why we think it's that. */
  reason: string
  sure: boolean
  maker: string | null
  model: string | null
  hardware: string | null
  private_address: boolean
  addresses: string[]
  /** The hardware address of the extender it's behind, if that's known. */
  through: string | null
  stands_for: number
  is_router: boolean
  /** Its details are encrypted with a key that isn't here. */
  unreadable: boolean
  answer: Answer | null
  answered_at: string | null
  /** Time to ask "Do you recognize this device?" */
  ask: boolean
  first_seen_at: string
  last_seen_at: string
  /** The latest finished scan saw it. */
  here: boolean
  starting: boolean
  /** Steps that are done. */
  steps: string[]
  /** What to do for this type of device, in this order (backend/app/network_steps.py). */
  checklist: string[]
  /** What its model MAY be affected by, newest first. Null: it couldn't be compared, which isn't "fine". */
  weaknesses: { found: { id: string; name: string; added: string }[]; count: number; settled: boolean } | null
  /** Which doors are open. Null: only for what's yours. */
  doors: DeviceDoors | null
  whose: Whose | null
  asset: Link | null
  computer: Link | null
  phone: Link | null
  /** Something on another page with the same name. */
  maybe: (Link & { place: Place }) | null
  /** Perhaps the same one, with a new address. */
  maybe_same: Link | null
  add_as: { name: string; asset_type: string; manufacturer: string | null; model: string | null }
}

/** A kind of door that's open (data/networkDoors.ts), and its port numbers. */
export interface OpenDoor {
  door: string
  numbers: number[]
  level: 'risky' | 'look' | 'expected'
  /** You said it's open on purpose. */
  allowed: boolean
}

export interface DeviceDoors {
  /** Why it can't be checked, in one word. */
  cannot: string | null
  state: 'waiting' | 'running' | 'done' | 'problem' | null
  problem: string | null
  /** Seconds until it may be checked again. */
  again_in: number
  /** The last results. `answered` false: silence, which isn't "all closed". */
  found: { at: string; answered: boolean; open: OpenDoor[]; to_close: string[] } | null
}

export interface NetworkMac {
  device_id: number
  name: string
  /** Scanning was turned on there. */
  on: boolean
  /** It checked in during the last few minutes. */
  listening: boolean
  checked_in_at: string | null
  state: string | null
}

export interface NetworkScan {
  id: number
  state: 'waiting' | 'running' | 'done' | 'problem'
  problem: string | null
  asked_at: string
  started_at: string | null
  finished_at: string | null
  found: number | null
  new: number | null
  this_is_home: boolean
  by_itself: boolean
}

export type YesNo = 'yes' | 'no' | 'unknown'

/** What you said about your network. Everything can be left out. */
export interface NetworkAnswers {
  router?: string | null
  extenders?: YesNo | null
  guest?: YesNo | null
  /** About the router: is it done? */
  admin_password?: YesNo | null
  updates?: YesNo | null
  /** WPA2 or WPA3. */
  wifi_security?: YesNo | null
  /** Turned off? */
  wps?: YesNo | null
  upnp?: YesNo | null
  file_sharing?: YesNo | null
  /** About how many devices. */
  count?: number | null
  /** Which kinds, as in data/networkQuestions.ts. */
  types?: string[] | null
  /** Went through the questions, or skipped them. */
  asked?: boolean
}

/** Something that raises the score, and by how much. */
export interface NetworkFix {
  key: string
  gain: number
  device: Link | null
}

/** How well the basics are covered (backend/app/network_score.py). */
export interface NetworkScore {
  /** Null while too little is checked. */
  score: number | null
  checked: number
  of: number
  /** How many more checks it takes for a number. */
  needed: number
  parts: {
    key: string
    most: number
    /** Null: nothing in this part is checked yet. */
    points: number | null
    of: number
    checks: { key: string; worth: number; points: number | null; done: number | null; of: number | null }[]
  }[]
  fixes: NetworkFix[]
  /** The score once all of those are done. Null without a score. */
  after: number | null
  /** When this server got the public list of known weaknesses. Null without one. */
  weakness_list: string | null
  trend: { change: number; same_checks: boolean } | null
}

/** What's different between the last two finished scans (backend/app/network.py). Lists of device numbers. */
export interface NetworkChanges {
  /** When the scan before the last one finished. */
  before: string
  new: number[]
  quiet: number[]
  /** Phones, laptops and the like: only how many, never which, because that says who's out. */
  quiet_carried: number
  recognized: number[]
}

export interface NetworkPage {
  agreed_at: string | null
  device_id: number | null
  macs: NetworkMac[]
  windows_computers: number
  scan: NetworkScan | null
  last_done: NetworkScan | null
  ask_again_in: number
  answers: NetworkAnswers
  answered_at: string | null
  /** Fewer were found than you said, so the Mac looks more often today. */
  looking_again: boolean
  devices: NetworkDevice[]
  /** Null until there have been two scans. */
  changes: NetworkChanges | null
  /** Who a device can belong to. */
  people: NetworkPerson[]
  /** Null before the first scan. */
  score: NetworkScore | null
}

export interface DeviceChange {
  name?: string | null
  kind?: string | null
  asset_id?: number | null
  computer_id?: number | null
  phone_id?: number | null
  steps?: Record<string, boolean>
}

const page = (answer: { data: NetworkPage }) => answer.data

export const getNetwork = () => api.get<NetworkPage>('/network').then(page)

/** "This is my home network": agree, and ask for the first scan. */
export const agreeToScan = (deviceId: number) =>
  api.post<NetworkPage>('/network/agree', { this_is_mine: true, device_id: deviceId }).then(page)

export const scanNow = (thisIsHome = false) =>
  api.post<NetworkPage>('/network/scans', { this_is_home: thisIsHome }).then(page)

export const saveNetwork = (change: { answers?: NetworkAnswers; device_id?: number }) =>
  api.patch<NetworkPage>('/network', change).then(page)

export const turnOffScanning = () => api.delete('/network').then(() => undefined)

export const answerDevices = (ids: number[], answer: Answer | null) =>
  api.post<NetworkPage>('/network/devices/answers', { ids, answer }).then(page)

/** Mark them as yours and add them to Asset Inventory, except any that may be there already. */
export const addDevices = (ids: number[]) => api.post<NetworkPage>('/network/devices/assets', { ids }).then(page)

export const changeDevice = (id: number, change: DeviceChange) =>
  api.patch<NetworkPage>(`/network/devices/${id}`, change).then(page)

/** "Some cheap devices can freeze or restart when checked. Check this device?" Yes. */
export const checkDoors = (id: number) =>
  api.post<NetworkPage>(`/network/devices/${id}/doors`, { check_this_device: true }).then(page)

/** Which kinds of door are open on purpose on this device; the others aren't. */
export const allowDoors = (id: number, onPurpose: string[]) =>
  api.patch<NetworkPage>(`/network/devices/${id}/doors`, { on_purpose: onPurpose }).then(page)

/** "Whose is it?" null: nobody in particular. */
export const giveDevices = (ids: number[], whose: Whose | null) =>
  api.post<NetworkPage>('/network/devices/people', { ids, whose }).then(page)

/** A new simple name, and devices for it straight away. */
export const addName = (name: string, ids: number[]) => api.post<NetworkPage>('/network/people', { name, ids }).then(page)

export const renameName = (id: number, name: string) => api.patch<NetworkPage>(`/network/people/${id}`, { name }).then(page)

/** Its devices stay, and belong to nobody in particular. */
export const removeName = (id: number) => api.delete<NetworkPage>(`/network/people/${id}`).then(page)

export const joinDevices = (id: number, into: number) =>
  api.post<NetworkPage>(`/network/devices/${id}/join`, { into }).then(page)

/** The command that turns scanning on, on a Mac that's paired already. */
export const getTurnOnCommand = (deviceId: number, server: string) =>
  api.get<InstallCommand>(`/devices/${deviceId}/update-command`, { params: { server, schedule: true, network: true } })
    .then((answer) => answer.data)

/** The command that adds a new Mac, ready to scan. */
export const getNewMacCommand = (code: string, server: string) =>
  api.get<InstallCommand>('/devices/install-command', {
    params: { platform: 'macos', code, server, schedule: true, network: true },
  }).then((answer) => answer.data)

/** After "Not mine", in this order. The names are the server's (backend/app/network_steps.py). */
export const NOT_MINE_STEPS = ['block', 'wifi_password', 'reconnect']

/** Every step after "Not mine" is done. */
export const finished = (device: NetworkDevice) => NOT_MINE_STEPS.every((step) => device.steps.includes(step))
