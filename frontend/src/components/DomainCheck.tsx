import { useCallback, useEffect, useId, useMemo, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  BadgeCheck,
  CheckCircle2,
  Globe,
  HelpCircle,
  Info,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  XCircle,
} from 'lucide-react'
import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from 'recharts'

import {
  addDomain,
  apiErrorMessage,
  getDomains,
  removeDomain,
  runDomainCheck,
  verifyDomain,
  type Domain,
  type DomainCheckResult,
  type DomainSeverity,
  type User,
} from '../services/api'
import { ago } from '../utils/dates'
import CopyButton from './CopyButton'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import CertificateWatch from './CertificateWatch'
import ServerDoors from './ServerDoors'
import { useLoading } from '../utils/useLoading'

const card = 'rounded-xl border border-slate-800 bg-[#0d1524] p-5'
const inputClass =
  'w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-500'
const primaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-60'
const secondaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-100 hover:border-cyan-400 disabled:cursor-not-allowed disabled:opacity-60'

// The chart matches the Overview's score chart.
const LINE_COLOR = '#0891b2'
const GRID_COLOR = '#1e293b'
const AXIS_TEXT = '#94a3b8'
const SURFACE = '#0d1524'

// Matches backend/app/domain_checks.py.
const WARNING_DAYS = 21
const URGENT_DAYS = 7
const SEVERITY_ORDER: Record<DomainSeverity, number> = { critical: 0, high: 1, medium: 2, low: 3, info: 4 }
const SEVERITY_LABELS: Record<DomainSeverity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  info: 'Info',
}
const SEVERITY_BADGES: Record<DomainSeverity, string> = {
  critical: 'border-red-400/50 bg-red-500/10 text-red-200',
  high: 'border-orange-400/50 bg-orange-500/10 text-orange-200',
  medium: 'border-amber-400/50 bg-amber-500/10 text-amber-200',
  low: 'border-slate-500 bg-slate-800 text-slate-200',
  info: 'border-slate-600 bg-slate-900 text-slate-300',
}

function dateTime(iso: string) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function shortDate(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

function daysUntil(iso: string) {
  return Math.floor((new Date(iso).getTime() - Date.now()) / 86_400_000)
}


function SeverityBadge({ severity }: { severity: DomainSeverity }) {
  return (
    <span className={`rounded-full border px-2 py-0.5 text-xs font-medium ${SEVERITY_BADGES[severity]}`}>
      {SEVERITY_LABELS[severity]}
    </span>
  )
}

// -----------------------------------------
// Results
// -----------------------------------------

function bySeverity(a: DomainCheckResult, b: DomainCheckResult) {
  return SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]
}

function Failure({ result }: { result: DomainCheckResult }) {
  return (
    <li className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <XCircle size={16} className="shrink-0 text-red-400" aria-hidden="true" />
        <h4 className="font-semibold text-white">{result.title}</h4>
        <SeverityBadge severity={result.severity} />
      </div>
      <p className="mt-2 text-sm text-slate-300">{result.detail}</p>
      {result.fix && (
        <p className="mt-2 text-sm text-slate-200">
          <span className="font-semibold text-cyan-300">How to fix: </span>
          {result.fix}
        </p>
      )}
    </li>
  )
}

function ResultList({
  results,
  icon: Icon,
  iconClass,
}: {
  results: DomainCheckResult[]
  icon: typeof CheckCircle2
  iconClass: string
}) {
  return (
    <ul className="mt-3 space-y-2">
      {results.map((result) => (
        <li key={result.key} className="flex items-start gap-3 text-sm">
          <Icon size={16} className={`mt-0.5 shrink-0 ${iconClass}`} aria-hidden="true" />
          <span>
            <span className="font-medium text-white">{result.title}</span>
            {result.severity !== 'info' && <span className="text-slate-400"> ({SEVERITY_LABELS[result.severity]})</span>}
            <span className="block text-slate-400">{result.detail}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

function Results({ results }: { results: DomainCheckResult[] }) {
  const failed = results.filter((r) => r.status === 'fail').sort(bySeverity)
  const unknown = results.filter((r) => r.status === 'unknown').sort(bySeverity)
  const passed = results.filter((r) => r.status === 'pass').sort(bySeverity)
  const info = results.filter((r) => r.status === 'info')

  return (
    <div className="space-y-5">
      <section aria-labelledby="domain-failed">
        <h3 id="domain-failed" className="font-semibold text-white">
          Needs fixing ({failed.length})
        </h3>
        {failed.length === 0 ? (
          <p className="mt-2 text-sm text-slate-400">Nothing to fix from this check.</p>
        ) : (
          <ul className="mt-3 space-y-3">
            {failed.map((result) => <Failure key={result.key} result={result} />)}
          </ul>
        )}
      </section>

      {unknown.length > 0 && (
        <section aria-labelledby="domain-unknown">
          <h3 id="domain-unknown" className="font-semibold text-white">Couldn’t check ({unknown.length})</h3>
          <p className="mt-1 text-sm text-slate-400">These don’t count towards the score.</p>
          <ResultList results={unknown} icon={HelpCircle} iconClass="text-slate-400" />
        </section>
      )}

      {info.length > 0 && (
        <section aria-labelledby="domain-info">
          <h3 id="domain-info" className="font-semibold text-white">For information</h3>
          <ResultList results={info} icon={Info} iconClass="text-cyan-300" />
        </section>
      )}

      {passed.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm font-medium text-cyan-300 hover:underline">
            Show what passed ({passed.length})
          </summary>
          <ResultList results={passed} icon={CheckCircle2} iconClass="text-emerald-400" />
        </details>
      )}
    </div>
  )
}

// -----------------------------------------
// Score over time
// -----------------------------------------

function ScoreHistory({ domain }: { domain: Domain }) {
  const summaryId = useId()
  const points = domain.history.filter((scan) => scan.score !== null)
  if (points.length === 0) return null
  const series = points.map((scan) => ({ ...scan, label: dateTime(scan.run_at) }))
  const first = points[0]
  const last = points[points.length - 1]
  const summary = points.length === 1
    ? `One check so far, scoring ${last.score}.`
    : `Over ${points.length} checks since ${shortDate(first.run_at)}, the score went from ${first.score} to ${last.score}.`

  return (
    <section aria-labelledby="domain-history" className={card}>
      <h3 id="domain-history" className="font-semibold text-white">Score over time</h3>
      <p id={summaryId} className="mt-1 text-sm text-slate-400">{summary}</p>

      {points.length > 1 && (
        <figure aria-describedby={summaryId} className="mt-4 h-56">
          <LineChart
            responsive
            title={`${domain.name} score over time`}
            desc={summary}
            data={series}
            margin={{ top: 12, right: 36, bottom: 0, left: -12 }}
            style={{ width: '100%', height: '100%' }}
          >
            <CartesianGrid vertical={false} stroke={GRID_COLOR} strokeWidth={1} />
            <XAxis
              dataKey="run_at"
              tickFormatter={shortDate}
              tick={{ fill: AXIS_TEXT, fontSize: 12 }}
              tickLine={false}
              axisLine={{ stroke: GRID_COLOR }}
              interval="preserveStartEnd"
              minTickGap={32}
            />
            <YAxis
              domain={[0, 100]}
              ticks={[0, 25, 50, 75, 100]}
              tick={{ fill: AXIS_TEXT, fontSize: 12 }}
              tickLine={false}
              axisLine={false}
              width={44}
            />
            <Tooltip
              content={(props) => {
                const point = props.payload?.[0]?.payload as (typeof series)[number] | undefined
                if (!props.active || !point) return null
                return (
                  <div className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm shadow-lg">
                    <p className="font-semibold text-white">{point.score} / 100</p>
                    <p className="text-xs text-slate-400">
                      {point.label} · {point.kind === 'verified' ? 'full check' : 'basic check'}
                    </p>
                  </div>
                )
              }}
              cursor={{ stroke: '#64748b', strokeWidth: 1 }}
              isAnimationActive={false}
            />
            <Line
              type="linear"
              dataKey="score"
              name="Domain score"
              stroke={LINE_COLOR}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              dot={{ r: 4, fill: LINE_COLOR, stroke: SURFACE, strokeWidth: 2 }}
              activeDot={{ r: 6, fill: LINE_COLOR, stroke: SURFACE, strokeWidth: 2 }}
              isAnimationActive={false}
              label={({ x, y, index, value }) =>
                index === series.length - 1 && value !== null && value !== undefined ? (
                  <text x={Number(x) + 8} y={Number(y)} dy={4} fill="#e2e8f0" fontSize={13} fontWeight={600}>
                    {value}
                  </text>
                ) : null
              }
            />
          </LineChart>
        </figure>
      )}

      <details className="mt-4 text-sm">
        <summary className="cursor-pointer font-medium text-cyan-300 hover:underline">Show checks as a table</summary>
        <div
          tabIndex={0}
          role="region"
          aria-label="Past checks"
          className="mt-3 max-h-64 overflow-auto rounded-lg border border-slate-800"
        >
          <table className="w-full text-left">
            <caption className="sr-only">Past checks of {domain.name}</caption>
            <thead className="sticky top-0 bg-slate-900 text-xs uppercase tracking-wide text-slate-400">
              <tr>
                <th scope="col" className="px-3 py-2 font-semibold">When</th>
                <th scope="col" className="px-3 py-2 font-semibold">Check</th>
                <th scope="col" className="px-3 py-2 text-right font-semibold">Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 tabular-nums">
              {[...domain.history].reverse().map((scan) => (
                <tr key={scan.id}>
                  <td className="px-3 py-2 text-slate-300">{dateTime(scan.run_at)}</td>
                  <td className="px-3 py-2 text-slate-300">{scan.kind === 'verified' ? 'Full' : 'Basic'}</td>
                  <td className="px-3 py-2 text-right text-white">{scan.score ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}

// -----------------------------------------
// One domain
// -----------------------------------------

function CertificateBanner({ expires }: { expires: string | null }) {
  if (!expires) return null
  const days = daysUntil(expires)
  if (days >= WARNING_DAYS) return null
  const urgent = days < URGENT_DAYS
  return (
    <p
      role="status"
      className={`flex items-start gap-3 rounded-lg border p-3 text-sm ${
        urgent ? 'border-red-400/40 bg-red-500/10 text-red-100' : 'border-amber-400/40 bg-amber-500/10 text-amber-100'
      }`}
    >
      <AlertTriangle size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
      <span>
        <strong>{days < 0 ? 'The HTTPS certificate has expired' : `The HTTPS certificate expires in ${days} day${days === 1 ? '' : 's'}`}</strong>
        {' '}({new Date(expires).toLocaleDateString(undefined, { dateStyle: 'medium' })}). Renew it, or check that
        automatic renewal is working, so visitors don’t see a security warning.
      </span>
    </p>
  )
}

function Verification({
  domain,
  canManage,
  busy,
  onVerify,
}: {
  domain: Domain
  canManage: boolean
  busy: boolean
  onVerify: () => void
}) {
  if (domain.verified_at) {
    return (
      <p className="flex items-start gap-2 text-sm text-slate-300">
        <BadgeCheck size={16} className="mt-0.5 shrink-0 text-emerald-400" aria-hidden="true" />
        <span>
          Verified on {dateTime(domain.verified_at)}. The record is looked up again before each full check; if
          it’s gone, verification is removed.
        </span>
      </p>
    )
  }
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-sm">
      <h3 className="font-semibold text-white">Show that {domain.name} is yours</h3>
      <p className="mt-1 text-slate-400">
        The full check requests a few sensitive addresses (like /.env and /.git) to make sure they aren’t public,
        so it only runs on a domain you’ve proved is yours. Add this TXT record at {domain.name} in your DNS
        provider’s settings:
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <code className="break-all rounded bg-slate-900 px-2 py-1 font-mono text-cyan-200">{domain.verification_record}</code>
        <CopyButton text={domain.verification_record} label="Copy record" />
      </div>
      <p className="mt-2 text-xs text-slate-400">
        This code belongs to this workspace only. DNS changes can take a few minutes, sometimes longer, to show up.
      </p>
      {canManage && (
        <button type="button" onClick={onVerify} disabled={busy} className={`${secondaryButton} mt-3`}>
          <ShieldCheck size={16} aria-hidden="true" />
          {busy ? 'Looking for the record…' : 'Check the record'}
        </button>
      )}
    </div>
  )
}

/** From the last check or the last look by itself, whichever is newer. */
function newestExpiry({ latest_scan: scan, certificate_watch: watch }: Domain) {
  const watched = watch?.checked_at && (!scan || watch.checked_at >= scan.run_at) ? watch : null
  return watched?.expires_at ?? scan?.certificate_expires_at ?? null
}

function DomainDetail({
  domain,
  canManage,
  onChanged,
  onRemoved,
}: {
  domain: Domain
  canManage: boolean
  onChanged: () => Promise<void>
  onRemoved: () => void
}) {
  const [busy, setBusy] = useState<'basic' | 'verified' | 'verify' | 'remove' | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const scan = domain.latest_scan
  const fullWaitUntil = domain.next_verified_scan_at

  async function run(action: 'basic' | 'verified' | 'verify') {
    setBusy(action)
    setError('')
    setNotice('')
    try {
      if (action === 'verify') {
        await verifyDomain(domain.id)
        setNotice(`${domain.name} is verified. You can now run the full check.`)
      } else {
        const result = await runDomainCheck(domain.id, action)
        setNotice(result.score === null ? 'Check finished. Nothing could be scored.' : `Check finished: ${result.score} / 100.`)
      }
    } catch (caught) {
      setError(apiErrorMessage(caught, 'The check could not be run. Try again in a minute.'))
    } finally {
      await onChanged()
      setBusy(null)
    }
  }

  async function remove() {
    if (!window.confirm(`Remove ${domain.name} and all its check results?`)) return
    setBusy('remove')
    setError('')
    try {
      await removeDomain(domain.id)
      onRemoved()
    } catch (caught) {
      setError(apiErrorMessage(caught, 'The domain could not be removed.'))
      setBusy(null)
    }
  }

  return (
    <div className="space-y-5">
      <section aria-labelledby="domain-heading" className={card}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 id="domain-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
              <Globe size={18} className="text-cyan-300" aria-hidden="true" />
              {domain.name}
              {domain.verified_at && (
                <span className="rounded-full border border-emerald-400/40 bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-200">
                  Verified
                </span>
              )}
            </h2>
            <p className="mt-1 text-sm text-slate-400">
              {scan
                ? `Last checked ${ago(scan.run_at)} (${scan.kind === 'verified' ? 'full check' : 'basic check'}).`
                : 'Not checked yet.'}
            </p>
          </div>
          {scan && (
            <p className="text-right">
              <span className="block text-4xl font-bold tabular-nums text-white">{scan.score ?? '—'}</span>
              <span className="text-xs text-slate-400">out of 100</span>
            </p>
          )}
        </div>

        <div className="mt-4 space-y-4">
          <CertificateBanner expires={newestExpiry(domain)} />

          {canManage ? (
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" onClick={() => run('basic')} disabled={busy !== null} className={primaryButton}>
                <RefreshCw size={16} aria-hidden="true" className={busy === 'basic' ? 'animate-spin motion-reduce:animate-none' : ''} />
                {busy === 'basic' ? 'Checking…' : 'Run basic check'}
              </button>
              <button
                type="button"
                onClick={() => run('verified')}
                disabled={busy !== null || !domain.verified_at || fullWaitUntil !== null}
                className={secondaryButton}
              >
                <ShieldCheck size={16} aria-hidden="true" />
                {busy === 'verified' ? 'Checking…' : 'Run full check'}
              </button>
              <button
                type="button"
                onClick={remove}
                disabled={busy !== null}
                className="inline-flex items-center gap-2 rounded-lg px-3 py-2.5 text-sm text-slate-300 hover:text-red-300"
              >
                <Trash2 size={16} aria-hidden="true" />
                Remove
              </button>
            </div>
          ) : (
            <p className="text-sm text-slate-400">Only owners can run checks or change domains.</p>
          )}
          {canManage && (
            <p className="text-xs text-slate-400">
              {!domain.verified_at
                ? 'The full check needs the domain to be verified first (below).'
                : fullWaitUntil
                  ? `The full check runs at most once an hour. Next one from ${dateTime(fullWaitUntil)}.`
                  : 'The full check also makes sure sensitive files and admin pages aren’t public.'}
              {' '}Checks can take up to 30 seconds.
            </p>
          )}

          <div aria-live="polite">
            {notice && <p className="text-sm text-emerald-300">{notice}</p>}
          </div>
          <FormError message={error} />

          <Verification domain={domain} canManage={canManage} busy={busy === 'verify'} onVerify={() => run('verify')} />
        </div>
      </section>

      {scan && (
        <section aria-labelledby="domain-results" className={card}>
          <h2 id="domain-results" className="sr-only">Results</h2>
          {scan.unreadable ? (
            <p className="text-sm text-amber-200">The details of this check can’t be read. Run the check again to replace them.</p>
          ) : (
            <Results results={scan.results} />
          )}
        </section>
      )}

      {canManage && domain.verified_at && <CertificateWatch key={`certificate-${domain.id}`} domain={domain} onChanged={onChanged} />}

      {canManage && domain.verified_at && <ServerDoors domain={domain} />}

      <ScoreHistory domain={domain} />
    </div>
  )
}

// -----------------------------------------
// The page
// -----------------------------------------

function HowItWorks() {
  return (
    <details className={`${card} text-sm text-slate-300`}>
      <summary className="cursor-pointer font-medium text-cyan-300 hover:underline">What’s checked, and how the score works</summary>
      <div className="mt-3 space-y-3">
        <p>
          <strong className="text-white">Basic check</strong> (any domain, public information only): DNS lookups for
          SPF, DMARC, common DKIM keys and DNSSEC, and a normal request to the homepage over https:// and http:// to
          read its certificate and security headers. Nothing else is requested.
        </p>
        <p>
          <strong className="text-white">Full check</strong> (verified domains only, at most once an hour): also asks
          for a fixed list of addresses that shouldn’t be public, like /.env, /.git/HEAD, /backup.zip and admin
          pages. Only the answer’s status is kept, never the content.
        </p>
        <p>
          <strong className="text-white">Score:</strong> each check is weighted by severity (critical 10, high 5,
          medium 3, low 1). The score is the share of that weight that passed. Any critical problem caps it at 40,
          and any high one at 70. Checks that couldn’t run, and DNSSEC, don’t count.
        </p>
        <p className="text-slate-400">
          Requests identify themselves as “SecurityHub-Check”, so site owners can recognise them. Private and
          internal addresses are never contacted.
        </p>
      </div>
    </details>
  )
}

export default function DomainCheck({ user }: { user: User }) {
  const canManage = user.role === 'owner'
  const [domains, setDomains] = useState<Domain[] | null>(null)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [name, setName] = useState('')
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState('')
  const inputId = useId()
  const loading = useLoading('Domains could not be loaded.')
  const { attempt, loaded, failed } = loading

  const show = useCallback((found: Domain[]) => {
    setDomains(found)
    setSelectedId((current) => (found.some((d) => d.id === current) ? current : found[0]?.id ?? null))
    loaded()
  }, [loaded])

  const load = useCallback(() => getDomains().then(show, failed), [show, failed])

  useEffect(() => {
    let ignore = false
    getDomains().then(
      (found) => !ignore && show(found),
      (caught) => !ignore && failed(caught),
    )
    return () => {
      ignore = true
    }
  }, [show, failed, attempt])

  const selected = useMemo(() => domains?.find((d) => d.id === selectedId) ?? null, [domains, selectedId])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setAdding(true)
    setError('')
    try {
      const created = await addDomain(name)
      setName('')
      await load()
      setSelectedId(created.id)
    } catch (caught) {
      setError(apiErrorMessage(caught, 'The domain could not be added.'))
    } finally {
      setAdding(false)
    }
  }

  return (
    <div className="space-y-5">
      <section aria-labelledby="domains-heading" className={card}>
        <h2 id="domains-heading" className="text-lg font-semibold text-white">Check your domain</h2>
        <p className="mt-1 max-w-3xl text-sm text-slate-400">
          See whether your domain protects its email from spoofing, serves its website securely, and keeps sensitive
          files private, with a plain-English fix for anything that needs work.
        </p>

        {canManage && loading.ready && (
          <form onSubmit={submit} className="mt-4 flex max-w-xl flex-wrap items-end gap-2">
            <div className="min-w-0 flex-1">
              <label htmlFor={inputId} className="mb-1 block text-sm font-medium text-slate-200">Domain</label>
              <input
                id={inputId}
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="yourbusiness.com"
                autoComplete="off"
                spellCheck={false}
                required
                className={inputClass}
              />
            </div>
            <button type="submit" disabled={adding || !name.trim()} className={primaryButton}>
              <Plus size={16} aria-hidden="true" />
              {adding ? 'Adding…' : 'Add domain'}
            </button>
          </form>
        )}
        <div className="mt-3">
          <FormError message={error} />
          <LoadError loading={loading} />
        </div>

        {domains && domains.length > 1 && (
          <div role="group" aria-label="Choose a domain" className="mt-4 flex flex-wrap gap-2">
            {domains.map((domain) => (
              <button
                key={domain.id}
                type="button"
                aria-pressed={domain.id === selectedId}
                onClick={() => setSelectedId(domain.id)}
                className={`rounded-lg border px-3 py-1.5 text-sm ${
                  domain.id === selectedId
                    ? 'border-cyan-400 bg-cyan-500/10 text-white'
                    : 'border-slate-700 text-slate-300 hover:text-white'
                }`}
              >
                {domain.name}
                {domain.latest_scan?.score != null && (
                  <span className="ml-2 tabular-nums text-slate-400">{domain.latest_scan.score}</span>
                )}
              </button>
            ))}
          </div>
        )}
      </section>

      {domains === null && !loading.error && <p className="text-sm text-slate-400">Loading domains…</p>}
      {domains?.length === 0 && (
        <p className={`${card} text-sm text-slate-400`}>
          {canManage ? 'Add your business’s domain above to run the first check.' : 'No domains have been added yet. An owner can add one.'}
        </p>
      )}

      {selected && (
        <DomainDetail
          key={selected.id}
          domain={selected}
          canManage={canManage}
          onChanged={load}
          onRemoved={() => {
            setSelectedId(null)
            void load()
          }}
        />
      )}

      <HowItWorks />
    </div>
  )
}
