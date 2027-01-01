// What Security Hub noticed, in words (backend/app/bad_day.py).
import type { Noticed } from '../services/api'
import { ago } from './dates.ts'

const CHANGES: Record<string, string> = {
  'auth.password_change': 'Your password was changed',
  'auth.password_reset': 'Your password was reset by email',
  'user.password_reset': 'Your password was reset',
  'auth.email_changed': 'Your email address was changed',
  'user.email_changed': 'Your email address was changed',
  'auth.two_step_on': 'Two-step sign-in was turned on',
  'auth.two_step_off': 'Two-step sign-in was turned off',
  'user.two_step_off': 'Two-step sign-in was turned off',
  'auth.two_step_codes': 'New recovery codes were made',
}
const STALE_DAYS = 7

const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { month: 'long', day: 'numeric' })
const times = (count: number) => (count === 1 ? 'once' : `${count} times`)

/** Facts, never a verdict: this can't know who it was, or what happened elsewhere. */
export function noticedFacts({ new_devices, wrong_passwords, wrong_codes, changes, devices }: Noticed) {
  return [
    ...new_devices.map((event) => {
      const place = [event.city, event.country].filter(Boolean).join(', ')
      return `A sign-in from a new device on ${day(event.occurred_at)}: ${event.browser ?? 'an unknown browser'} on ${event.os ?? 'an unknown system'}${place ? `, ${place}` : ''}. Was this you?`
    }),
    ...(wrong_codes ? [`Someone typed your right password but a wrong two-step code ${times(wrong_codes)}. If it wasn’t you, change your password.`] : []),
    ...(wrong_passwords ? [`Someone tried a wrong password for your account ${times(wrong_passwords)}. It may have been you.`] : []),
    ...changes.map((change) =>
      `${CHANGES[change.action] ?? 'Your sign-in details were changed'} on ${day(change.occurred_at)}${change.by_you ? ' from your account' : ', by someone else'}. Did you expect that?`),
    ...devices.flatMap((device) => {
      if (!device.checked_at) return [`${device.name} was never checked, so we don’t know how it is.`]
      const old = Date.now() - Date.parse(device.checked_at) > STALE_DAYS * 86_400_000
      const last = `${device.name} was last checked ${ago(device.checked_at)}`
      return [
        ...(device.to_fix ? [`${last}, with ${device.to_fix} ${device.to_fix === 1 ? 'thing' : 'things'} to fix.`] : []),
        ...(old && !device.to_fix ? [`${last}, so we don’t know how it is now.`] : []),
      ]
    }),
  ]
}
