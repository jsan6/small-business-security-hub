// Breach alerts (backend/app/breach_watch.py): off unless whoever runs the server switched them on. Only your own.
import { api } from './api'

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
export interface BreachWatches { on: boolean; most: number; watches: BreachWatch[] }

const PATH = '/breach-watch'
export const getBreachWatches = () => api.get<BreachWatches>(PATH).then((answer) => answer.data)
export const watchAddress = (address: string) => api.post<BreachWatch>(PATH, { address, agreed: true }).then((answer) => answer.data)
export const markBreachesSeen = (id: number) => api.patch<BreachWatch>(`${PATH}/${id}`, { seen: true }).then((answer) => answer.data)
export const stopWatching = (id: number) => api.delete(`${PATH}/${id}`)
