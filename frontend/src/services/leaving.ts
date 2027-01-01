// Leaving checklists (backend/app/leaving.py). For owners of a business.
import { api } from './api'

export type StepState = 'done' | 'not_needed' | 'open'
export interface Leaving {
  id: number
  started_at: string
  finished_at: string | null
  /** Its data key isn't here: nothing in it can be shown or changed. */
  unreadable: boolean
  name: string | null
  steps: Record<string, { state: 'done' | 'not_needed'; on: string }>
  user_id: number | null
  /** Null: they never had a sign-in here. */
  can_sign_in: boolean | null
  accounts: string[]
  phones: string[]
}
export interface LeavingLists { items: Leaving[]; people: { id: number; name: string }[] }

const PATH = '/leaving'
export const getLeaving = () => api.get<LeavingLists>(PATH).then((answer) => answer.data)
export const startLeaving = (who: { user_id: number } | { name: string }) => api.post<Leaving>(PATH, who).then((answer) => answer.data)
export const setLeavingStep = (id: number, step: string, state: StepState) => api.patch<Leaving>(`${PATH}/${id}`, { step, state }).then((answer) => answer.data)
export const finishLeaving = (id: number, finished: boolean) => api.patch<Leaving>(`${PATH}/${id}`, { finished }).then((answer) => answer.data)
export const removeLeaving = (id: number) => api.delete(`${PATH}/${id}`)
