import { useEffect, useState } from 'react'
import { ArrowLeft, Shield } from 'lucide-react'

import Later, { PageProblem } from '../components/Later'
import SiteLinks from '../components/SiteLinks'
import { api, type User } from '../services/api'
import { todayISO } from '../utils/dates'
import { App } from '../utils/parts'
import { answerFrom, memoryStorage, movedTo, type DemoName } from './demo'

const DEMOS: Record<DemoName, { title: string; who: string; load: () => Promise<{ default: object }> }> = {
  home: { title: 'A household', who: 'The Riveras are', load: () => import('./home.json') },
  business: { title: 'A small business', who: 'Corner Bakery is', load: () => import('./business.json') },
}

/** Before any of the app runs: no server to ask, and nothing of this browser to read or write. */
async function start(name: DemoName): Promise<User> {
  for (const store of ['localStorage', 'sessionStorage']) Object.defineProperty(window, store, { configurable: true, value: memoryStorage() })
  api.defaults.adapter = () => Promise.reject(new Error('The demo isn’t ready yet.'))
  const recording = movedTo(JSON.stringify((await DEMOS[name].load()).default), todayISO())
  api.defaults.adapter = answerFrom(recording)
  return (JSON.parse(recording) as { '/auth/status': { user: User } })['/auth/status'].user
}

/** /demo: the whole app with made-up people. Only where the server's owner switched it on. */
export default function DemoPage() {
  const [running, setRunning] = useState<{ name: DemoName; user: User } | null>(null)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    if (!running) document.title = 'Demo · Security Hub'
  }, [running])

  const open = (name: DemoName) => {
    setProblem('')
    start(name).then((user) => setRunning({ name, user }), () => setProblem('The demo couldn’t start. Reload the page and try again.'))
  }

  if (running) {
    const other = running.name === 'home' ? 'business' : 'home'
    return (
      <>
        <div role="note" aria-label="Demo" className="flex flex-wrap items-center justify-center gap-x-4 bg-warn-fill px-4 py-1 text-sm text-on-warn">
          <span><strong>Demo.</strong> {DEMOS[running.name].who} made up. Nothing you do here is saved.</span>
          <button type="button" onClick={() => { setRunning(null); open(other) }} className="min-h-11 font-semibold underline underline-offset-2">See {other === 'home' ? 'a household' : 'a business'}</button>
          <a href="/" className="inline-flex min-h-11 items-center font-semibold underline underline-offset-2">Leave the demo</a>
        </div>
        <p aria-hidden="true" className="pointer-events-none fixed bottom-3 right-3 z-[60] rounded-full bg-warn-fill px-3 py-1 text-xs font-bold text-on-warn">Demo</p>
        <Later waiting={<p role="status" className="p-10 text-center text-sm text-body">Opening the demo…</p>} problem={<PageProblem />}>
          <App key={running.name} user={running.user} onUserChange={() => {}} onSignedOut={() => setRunning(null)} />
        </Later>
      </>
    )
  }

  return (
    <div className="min-h-screen bg-page px-4 py-8 text-ink">
      <div className="mx-auto max-w-xl">
        <a href="/" className="inline-flex min-h-11 items-center gap-2 text-sm text-link underline-offset-2 hover:underline"><ArrowLeft size={16} aria-hidden="true" /> Back to sign in</a>
        <p className="mt-4 mb-6 flex items-center gap-3 text-sm font-bold tracking-wide text-ink"><Shield size={22} aria-hidden="true" className="text-link" /> DEMO</p>
        <main>
          <h1 className="text-2xl font-semibold tracking-tight text-ink">Look around first</h1>
          <p className="mt-2 leading-7 text-body">This is the whole app with made-up people and devices. Click anything. Nothing you type or change is sent or saved, and it starts over each time.</p>
          <div className="mt-6 grid gap-3 sm:grid-cols-2">
            {(Object.keys(DEMOS) as DemoName[]).map((name) => <button key={name} type="button" onClick={() => open(name)} className="btn btn-main">{DEMOS[name].title}</button>)}
          </div>
          <p role="alert" className="mt-4 text-sm text-bad">{problem}</p>
        </main>
        <footer className="mt-10 border-t border-line pt-4 text-sm"><SiteLinks /></footer>
      </div>
    </div>
  )
}
