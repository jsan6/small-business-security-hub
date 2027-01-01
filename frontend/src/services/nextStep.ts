import { api, type ReminderPage } from './api'

/** From what can't wait to what can. The order is docs/next-step-order.md, and the server keeps to it. */
export type StepLevel =
  | 'now' | 'open' | 'first' | 'accounts' | 'router' | 'late' | 'repair' | 'gaps' | 'questions' | 'soon' | 'network' | 'small'

export interface Step {
  key: string
  kind: string
  level: StepLevel
  title: string
  detail: string
  page: ReminderPage
  control: string | null
}

export interface NextStepData {
  step: Step | null
  more: Step[]
  /** How many more there are after those. */
  left: number
}

export async function getNextStep(today: string): Promise<NextStepData> {
  const response = await api.get<NextStepData>('/next-step', { params: { today, utc_offset_minutes: -new Date().getTimezoneOffset() } })
  return response.data
}
