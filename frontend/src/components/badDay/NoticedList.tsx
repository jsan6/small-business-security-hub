import { useEffect, useState } from 'react'

import { getNoticed, type Noticed } from '../../services/api'
import { noticedFacts } from '../../utils/noticed'
import { useLoading } from '../../utils/useLoading'
import LoadError from '../LoadError'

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

  const lines = noticed ? noticedFacts(noticed) : []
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
