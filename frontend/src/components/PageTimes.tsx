import { useEffect, useState } from 'react'

import { apiErrorMessage, getPageTimes, updateWorkspace, type PageTimes as Times, type User, type WorkspaceSettings } from '../services/api'
import { PAGE_USES, type PageUse } from '../utils/pageCounts'
import { useWorkspace } from '../workspace'

const nameOf = (name: string) => Object.hasOwn(PAGE_USES, name) ? PAGE_USES[name as PageUse] : name

/** On the Account page: how often pages are opened. Everyone reads that it's counted; owners see the numbers and the switch. */
export default function PageTimes({ user, onChange }: { user: Pick<User, 'role'>; onChange: (settings: WorkspaceSettings) => void }) {
  const { count_pages: counting, say } = useWorkspace()
  const isOwner = user.role === 'owner'
  const [open, setOpen] = useState(false)
  const [times, setTimes] = useState<Times | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return
    let current = true
    getPageTimes().then((answer) => current && setTimes(answer), (err) => current && setError(apiErrorMessage(err, 'The numbers couldn’t be loaded. Try again.')))
    return () => { current = false }
  }, [open, counting])

  async function change(on: boolean) {
    setBusy(true)
    setError('')
    try {
      onChange(await updateWorkspace({ count_pages: on }))
    } catch (err) {
      setError(apiErrorMessage(err, 'That couldn’t be saved. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="page-times-heading" className="card p-5 sm:p-6">
      <h2 id="page-times-heading" className="text-lg font-semibold text-ink">What gets used</h2>
      <p className="mt-1 max-w-2xl text-sm leading-6 text-quiet">
        {counting ? 'Security Hub counts how often its pages are opened.' : 'How often pages are opened isn’t counted.'}{' '}
        {counting && <>Never who opened them, or what anyone typed. “I think I got hacked” and the guides aren’t counted at all. Only {say('this workspace’s owners', 'the owners of your home')} can see the numbers.</>}
      </p>
      {error && <p role="alert" className="mt-3 text-sm text-bad">{error}</p>}
      {isOwner && (
        <label className="mt-3 flex min-h-11 items-center gap-3 text-sm text-ink">
          <input type="checkbox" checked={Boolean(counting)} disabled={busy} onChange={(event) => void change(event.target.checked)} className="h-4 w-4 accent-accent" />
          <span>Count how often pages are opened <span className="block text-quiet">Switching it off also deletes the numbers.</span></span>
        </label>
      )}
      {isOwner && counting && (
        <details className="mt-2" onToggle={(event) => setOpen(event.currentTarget.open)}>
          <summary className="inline-flex min-h-11 cursor-pointer items-center text-sm font-medium text-link">See the numbers</summary>
          {times && (times.pages.length === 0 ? <p className="text-sm text-quiet">Nothing yet. Come back in a day or two.</p> : (
            <table className="mt-2 w-full max-w-xl text-left text-sm">
              <caption className="sr-only">How often each page and button was used</caption>
              <thead className="text-xs text-quiet">
                <tr><th scope="col" className="py-2 font-medium">Page or button</th><th scope="col" className="px-3 py-2 text-right font-medium">This week</th><th scope="col" className="py-2 text-right font-medium">4 weeks</th></tr>
              </thead>
              <tbody className="divide-y divide-line">
                {times.pages.map((page) => (
                  <tr key={page.name}>
                    <th scope="row" className="py-2 font-normal text-ink">{nameOf(page.name)}</th>
                    <td className="px-3 py-2 text-right tabular-nums text-ink">{page.this_week.toLocaleString()}</td>
                    <td className="py-2 text-right tabular-nums text-ink">{page.last_4_weeks.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ))}
        </details>
      )}
    </section>
  )
}
