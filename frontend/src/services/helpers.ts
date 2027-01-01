// Family helper (backend/app/helpers.py): someone you trust sees your score and to-dos, and can't change anything.
import { api } from './api'

export interface Helper {
  id: number
  /** invited: a code nobody used yet. waiting: someone typed it, and an owner has to say yes. */
  state: 'invited' | 'waiting' | 'active'
  name: string | null
  email: string | null
  code_expires_at: string | null
  confirmed_at: string | null
  looked_at: string | null
}
export interface Helpers { available: boolean; most: number; helpers: Helper[] }
export interface HelperCode { id: number; code: string; code_expires_at: string }

/** A home you help. No name until they've said yes. */
export interface HelpedHome { id: number; state: 'waiting' | 'active'; name: string | null }
export interface Helping { available: boolean; homes: HelpedHome[] }
export type ScorePart = 'controls' | 'devices' | 'network' | 'accounts' | 'risks' | 'actions'
/** Everything a helper sees. */
export interface Look {
  name: string
  score: number | null
  parts: { part: ScorePart; points: number; most: number }[]
  tasks: { title: string; due_date: string | null; priority: 'low' | 'medium' | 'high' }[]
  more_tasks: number
}

export const getHelpers = () => api.get<Helpers>('/helpers').then((answer) => answer.data)
export const makeHelperCode = (password: string, code?: string) => api.post<HelperCode>('/helpers', { password, code }).then((answer) => answer.data)
export const confirmHelper = (id: number) => api.post(`/helpers/${id}/confirm`)
export const endHelper = (id: number) => api.delete(`/helpers/${id}`)
export const getHelping = () => api.get<Helping>('/helping').then((answer) => answer.data)
export const offerHelp = (code: string) => api.post<HelpedHome>('/helping', { code }).then((answer) => answer.data)
export const lookAtHome = (id: number) => api.get<Look>(`/helping/${id}`).then((answer) => answer.data)
export const stopHelping = (id: number) => api.delete(`/helping/${id}`)
