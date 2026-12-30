import { useEffect, useState } from 'react'

import { getNoticed, type Noticed } from '../../services/api'
import { ago } from '../../utils/dates'
import { useLoading } from '../../utils/useLoading'
import LoadError from '../LoadError'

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
function facts({ new_devices, wrong_passwords, wrong_codes, changes, devices }: Noticed) {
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

export default function NoticedList() {
  const [noticed, setNoticed] = useState<Noticed | null>(null)
  const loading = useLoading('We couldn’t load what Security Hub noticed. You can start anyway.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getNoticed()
      .then((value) => {
        if (!current) return
        setNoticed(value)
        loaded()
      })
      .catch((err) => current && failed(err))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  const lines = noticed ? facts(noticed) : []
  return (
    <section aria-labelledby="noticed-heading" className="rounded-xl border border-slate-700 bg-slate-900/70 p-5 text-sm leading-6">
      <h2 id="noticed-heading" className="text-base font-semibold text-white">
        What Security Hub noticed
      </h2>
      <div className="mt-3 space-y-3 text-slate-200">
        <LoadError loading={loading} />
        {!noticed && !loading.error && <p role="status">Looking…</p>}
        {lines.length > 0 && (
          <ul className="list-disc space-y-2 pl-5">
            {lines.map((line, index) => <li key={index}>{line}</li>)}
          </ul>
        )}
        {noticed && (
          <p className="text-slate-300">
            {lines.length === 0 && <>We didn’t notice anything unusual <strong className="text-white">in Security Hub</strong>. </>}
            This is your own last {noticed.days} days in Security Hub only. We can’t see your email, bank or other accounts.
          </p>
        )}
      </div>
    </section>
  )
}
