// What a device's own page says to do next: the most urgent thing first.
import { stepWords } from './networkSteps.ts'

interface Shown {
  kind: string
  answer: string | null
  unreadable: boolean
  is_router: boolean
  steps: string[]
  checklist: string[]
  computer: object | null
  phone: object | null
  weaknesses: { count: number; settled: boolean } | null
  doors: { found: { to_close: string[] } | null } | null
}

const AFTER_NOT_MINE: [string, string][] = [
  ['block', 'Block it in your router'],
  ['wifi_password', 'Change your Wi-Fi password'],
  ['reconnect', 'Reconnect your own devices with the new password'],
]

/** One sentence. Never "it's safe": only that there's nothing left on our list. */
export function nextStep(device: Shown, doorTitle: (door: string) => string): string {
  if (device.unreadable) return 'Its details can’t be read here, because the key they were saved with is missing.'
  if (device.answer === 'not_mine') {
    const left = AFTER_NOT_MINE.find(([step]) => !device.steps.includes(step))
    return left ? `You said it isn’t yours. ${left[1]}.` : 'You said it isn’t yours, and you did all three steps.'
  }
  if (device.answer !== 'mine') return 'Find out whether it’s yours, and say so on the Network page.'
  if (device.weaknesses?.count && !device.weaknesses.settled) return 'Install its latest update. Its model may be affected by a known weakness.'
  const [door] = device.doors?.found?.to_close ?? []
  if (door) return `Close a door that’s better closed: ${doorTitle(door)}.`
  if (device.is_router) return 'Go through the steps under “Your router” on the Network page.'
  const step = device.checklist.find((key) => !device.steps.includes(key))
  if (step) return `${stepWords(device.kind, step)?.title ?? 'Go through its steps'}.`
  if (device.kind === 'computer' && !device.computer) return 'Install the checker on it.'
  if ((device.kind === 'phone' || device.kind === 'tablet') && !device.phone) return 'Run the phone check.'
  return 'Nothing on our list right now. Look at its updates again now and then.'
}
