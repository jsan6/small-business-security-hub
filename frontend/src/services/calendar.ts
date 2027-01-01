// The security calendar (backend/app/calendar_api.py). For owners, and off until one of them turns it on.
import { api } from './api'

export type CalendarKey = 'backup' | 'router' | 'devices' | 'access'
export interface CalendarItem {
  key: CalendarKey
  every_days: number
  /** YYYY-MM-DD */
  next_on: string
  done_on: string | null
}
export interface SecurityCalendar { on: boolean; items: CalendarItem[] }

const PATH = '/calendar'
export const getCalendar = () => api.get<SecurityCalendar>(PATH).then((answer) => answer.data)
export const turnCalendarOn = () => api.post<SecurityCalendar>(PATH).then((answer) => answer.data)
export const calendarDone = (key: CalendarKey) => api.patch<SecurityCalendar>(`${PATH}/${key}`, { done: true }).then((answer) => answer.data)
export const calendarMove = (key: CalendarKey, next_on: string) => api.patch<SecurityCalendar>(`${PATH}/${key}`, { next_on }).then((answer) => answer.data)
export const turnCalendarOff = () => api.delete(PATH)
