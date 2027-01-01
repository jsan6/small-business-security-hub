// Breach alerts (backend/app/breach_watch.py): off unless whoever runs the server switched them on. Only your own.
import { api, type WaitingCode } from './api'

export interface Breach {
  name: string
  title: string
  domain: string
  date: string | null
  /** What was in it, in Have I Been Pwned's words: "Passwords". */
  leaked: string[]
  /** Found since you've been watching, and not marked as seen. */
  new: boolean
}
export interface BreachWatch {
  id: number
  address: string | null
  unreadable: boolean
  breaches: Breach[]
  agreed_at: string
  /** Null until the first answer. */
  checked_at: string | null
}
export interface BreachWatches {
  on: boolean
  most: number
  watches: BreachWatch[]
  /** Your own address, if it's confirmed: it can be watched without another code. */
  proven: string | null
  /** Whether a code can be sent to another address. */
  can_send: boolean
  /** Another address of yours that waits for the code we sent there. */
  waiting: (WaitingCode & { address: string }) | null
}

const PATH = '/breach-watch'
export const getBreachWatches = () => api.get<BreachWatches>(PATH).then((answer) => answer.data)
export const watchAddress = (address: string) => api.post<BreachWatches>(PATH, { address, agreed: true }).then((answer) => answer.data)
export const finishWatching = (code: string) => api.post<BreachWatches>(`${PATH}/code`, { code }).then((answer) => answer.data)
export const stopWaiting = () => api.delete<BreachWatches>(`${PATH}/code`).then((answer) => answer.data)
export const markBreachesSeen = (id: number) => api.patch<BreachWatch>(`${PATH}/${id}`, { seen: true }).then((answer) => answer.data)
export const stopWatching = (id: number) => api.delete(`${PATH}/${id}`)
