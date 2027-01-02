// How far you got with a guide (backend/app/guides.py). Only you see it.
import { api } from './api'

export type GuideKey = 'credit_freeze' | 'footprint' | 'new_phone' | 'we_moved'
export interface GuideProgress {
  guide: GuideKey
  /** Each step you did, and the day: YYYY-MM-DD. */
  done: Record<string, string>
  unreadable: boolean
  remind_on: string | null
}

export const getGuides = () => api.get<GuideProgress[]>('/guides').then((answer) => answer.data)
export const saveGuide = (guide: GuideKey, done: string[], remind_on: string | null) =>
  api.put<GuideProgress>(`/guides/${guide}`, { done, remind_on }).then((answer) => answer.data)
export const forgetGuide = (guide: GuideKey) => api.delete(`/guides/${guide}`)
