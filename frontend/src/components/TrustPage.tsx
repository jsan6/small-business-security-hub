import { useEffect, useState, type ReactNode } from 'react'
import { ArrowLeft, ExternalLink, Eye, EyeOff, Shield } from 'lucide-react'

import { getPrivacyFacts, PRIVACY_PATH, type PrivacyFacts } from '../services/api'
import type { WorkspaceProfile } from '../data/controls'
import SiteLinks from './SiteLinks'
import { WhoSeesTable } from './WhoSeesWhat'

const CODE = 'https://github.com/jsan6/small-business-security-hub'

const SEES = [
  'What you type in: your list of devices and accounts, your answers, your risks and tasks.',
  'From a computer with our checker: its name, model and system, and whether settings such as the firewall, updates and backup are on.',
  'From a Mac, also which of 16 well-known apps are on it, and their versions. Nothing about any other app.',
  'From a phone: only your own answers about it.',
  'If you turn on the Network page: the devices on your Wi-Fi, and their names and makers.',
  'When you sign in: the time, the browser, and the internet address you came from.',
]
const NEVER_SEES = [
  'Your passwords for other sites, your PINs or your recovery codes. There’s no place to type them.',
  'Your files, photos, emails or messages.',
  'The websites you visit, or what anyone does online.',
  'Your Wi-Fi password.',
  'Your answers in the 2-minute check, and messages you paste into the scam check. Those stay in your browser.',
]

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="border-t border-line pt-6">
      <h2 id={id} className="text-lg font-semibold text-ink">{title}</h2>
      <div className="mt-3 space-y-3 leading-7 text-body">{children}</div>
    </section>
  )
}

/** For anyone who wonders whether to trust this: what it can see and what it can't, in a few minutes. */
export default function TrustPage() {
  const [facts, setFacts] = useState<PrivacyFacts | null>(null)
  const [profile, setProfile] = useState<WorkspaceProfile>('personal')
  useEffect(() => {
    document.title = 'What Security Hub can and can’t see'
    // Only for where the data lives. Without an answer, the page says what's true everywhere.
    getPrivacyFacts().then(setFacts, () => {})
  }, [])

  const choice = (value: WorkspaceProfile, words: string) => (
    <button type="button" aria-pressed={profile === value} onClick={() => setProfile(value)} className={`btn btn-quiet btn-small ${profile === value ? 'border-accent-line bg-accent-soft' : ''}`}>{words}</button>
  )

  return (
    <div className="min-h-screen bg-page px-4 py-8 text-ink">
      <div className="mx-auto max-w-3xl">
        <a href="/" className="inline-flex min-h-11 items-center gap-2 text-sm text-link underline-offset-2 hover:underline"><ArrowLeft size={16} aria-hidden="true" /> Back to Security Hub</a>
        <main className="mt-4 space-y-8">
          <div>
            <h1 className="flex items-center gap-3 text-2xl font-semibold tracking-tight text-ink"><Shield size={24} aria-hidden="true" className="shrink-0 text-link" /> What Security Hub can and can’t see</h1>
            <p className="mt-3 leading-7 text-body">It keeps a list of what’s well protected and what isn’t. You should know who can read that.</p>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <section aria-labelledby="trust-sees" className="card p-5">
              <h2 id="trust-sees" className="flex items-center gap-2 text-lg font-semibold text-ink"><Eye size={19} aria-hidden="true" /> What it sees</h2>
              <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-body">{SEES.map((line) => <li key={line}>{line}</li>)}</ul>
            </section>
            <section aria-labelledby="trust-never" className="card p-5">
              <h2 id="trust-never" className="flex items-center gap-2 text-lg font-semibold text-ink"><EyeOff size={19} aria-hidden="true" /> What it never sees</h2>
              <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-body">{NEVER_SEES.map((line) => <li key={line}>{line}</li>)}</ul>
            </section>
          </div>
          <p className="leading-7 text-body">The checker only reads settings. It never changes one, and it can’t be told to run anything else.</p>

          <Section id="trust-who" title="Who sees what">
            <p>The owner is whoever created the account. They can add members: family, or colleagues.</p>
            <div role="group" aria-label="Show it for" className="flex flex-wrap gap-2">{choice('personal', 'At home')}{choice('business', 'In a business')}</div>
            <WhoSeesTable profile={profile} helpers={profile === 'personal' && Boolean(facts?.hosted)} />
            <p>Other homes and businesses on the same Security Hub see nothing of yours. Whoever runs the server isn’t shown any of it in the app. But they have the database, so they could read the parts that aren’t encrypted.</p>
          </Section>

          <Section id="trust-where" title="Where it’s kept">
            {facts === null ? <p>In one database, on the computer or server this Security Hub runs on.</p>
              : facts.hosted ? <p>In one database, on the server this site runs on. The company that runs that server stores it for us.</p>
                : <p>In one file, on the computer this Security Hub runs on. There’s no copy in a cloud, unless someone put a backup there.</p>}
            <p>
              <strong className="text-ink">Encrypted,</strong> with a key that’s kept apart from the database: results of checks, your answers about phones and online accounts, what was found on your network, and two-step secrets.
              Your own password is stored in a form that can’t be turned back into it.
            </p>
            <p><strong className="text-ink">Not encrypted:</strong> names, email addresses, your list of devices, risks, tasks and notes. So don’t write a password in a note.</p>
            <p>No ads, no outside trackers, and nothing is sold. <a href={PRIVACY_PATH} className="text-link underline underline-offset-2">Everything that’s kept, and for how long</a></p>
          </Section>

          <Section id="trust-yours" title="It’s yours to take or delete">
            <p>On the Account page you can download your data as a file, leave, or delete everything. Deleting happens at once. Copies in backups go when those backups are replaced.</p>
          </Section>

          <Section id="trust-check" title="You don’t have to believe us">
            <p>All the code is public, so anyone can look at what it does. Nobody from outside has done a full security test of it yet. When that changes, this page will say so.</p>
            <p><a href={CODE} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1.5 font-medium text-link underline-offset-2 hover:underline">Read the code on GitHub <ExternalLink size={14} aria-hidden="true" /><span className="sr-only">(opens a new tab)</span></a></p>
          </Section>
        </main>
        <footer className="mt-10 border-t border-line pt-4 text-sm"><SiteLinks /></footer>
      </div>
    </div>
  )
}
