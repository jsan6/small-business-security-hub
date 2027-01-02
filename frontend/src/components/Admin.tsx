import { useEffect, useState } from 'react'
import { Building2, Home, Lock, UserCheck, UserPlus, Users } from 'lucide-react'

import { getAdminOverview, type AdminOverview } from '../services/api'
import SignupLinks from './SignupLinks'
import UsageCounts from './UsageCounts'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

function Stat({ label, value, detail, Icon }: { label: string; value: number; detail?: string; Icon: typeof Users }) {
  return (
    <div className="card p-5">
      <p className="flex items-center gap-2 text-sm text-quiet">
        <Icon size={16} aria-hidden="true" />
        {label}
      </p>
      <p className="mt-2 text-3xl font-semibold tabular-nums text-ink">{value.toLocaleString()}</p>
      {detail && <p className="mt-1 text-xs text-quiet">{detail}</p>}
    </div>
  )
}

/** Server-wide totals for whoever runs this Security Hub. Counts only, never anyone's records. */
export default function Admin() {
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const loading = useLoading('Unable to load the admin totals.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let ignore = false

    getAdminOverview()
      .then((data) => {
        if (ignore) return
        setOverview(data)
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  return (
    <div className="space-y-8 text-ink">
      <div>
        <div className="flex items-center gap-2 text-sm text-quiet">
          <span>Server</span>
          <span aria-hidden="true">/</span>
          <span className="text-ink">Admin</span>
        </div>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight text-ink">Admin</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-quiet">
          Totals across everyone using this Security Hub.
        </p>
      </div>

      <p className="flex max-w-3xl items-start gap-3 rounded-lg border border-line bg-card p-4 text-sm leading-6 text-body">
        <Lock size={18} className="mt-0.5 shrink-0 text-link" aria-hidden="true" />
        <span>
          Admin shows counts only. It never shows another workspace’s people, devices, domains, risks or answers, and it
          doesn’t open their pages: everywhere else, you see only your own workspace.
        </span>
      </p>

      <LoadError loading={loading} />

      {!overview && !loading.error && (
        <p role="status" className="text-sm text-quiet">Loading…</p>
      )}

      {overview && (
        <section aria-labelledby="admin-totals" className="space-y-4">
          <h2 id="admin-totals" className="text-lg font-semibold text-ink">Accounts and workspaces</h2>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <Stat label="Workspaces" value={overview.workspaces} Icon={Building2} />
            <Stat label="Personal workspaces" value={overview.personal_workspaces} Icon={Home} />
            <Stat label="Business workspaces" value={overview.business_workspaces} Icon={Building2} />
            <Stat
              label="Accounts"
              value={overview.accounts}
              detail={`${overview.accounts - overview.active_accounts} deactivated`}
              Icon={Users}
            />
            <Stat label="Active accounts" value={overview.active_accounts} Icon={UserCheck} />
            <Stat
              label="New accounts"
              value={overview.new_accounts_7_days}
              detail={`in the last 7 days · ${overview.new_accounts_30_days} in the last 30`}
              Icon={UserPlus}
            />
          </div>
        </section>
      )}

      <UsageCounts />

      <SignupLinks />
    </div>
  )
}
