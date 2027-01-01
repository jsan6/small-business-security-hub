import type { User } from '../services/api'
import whoSeesWhat from '../data/whoSeesWhat.json'
import { useWorkspace } from '../workspace'

type Row = keyof typeof whoSeesWhat
type Role = 'owner' | 'member' | 'helper'
type Access = { see: string; change: string }

const ROWS = Object.keys(whoSeesWhat) as Row[]

/** In a few words. The codes come from a test that tries it on the real server (backend/tests/test_who_sees_what.py). */
function inWords({ see, change }: Access, row: Row): string {
  if (see === 'none') return 'Nothing'
  if (see === 'part') return 'Titles, dates and priorities'
  if (see === 'own') return 'Only their own'
  if (row === 'score') return 'See it'
  return change === 'all' ? 'See and change' : change === 'own' ? 'See all, change their own' : 'See'
}

/** On the Account page, for everyone: who can see and change what. */
export default function WhoSeesWhat({ user }: { user: Pick<User, 'role' | 'server_hosted'> }) {
  const { profile, say } = useWorkspace()
  // Helpers are only for homes on a shared server.
  const helpers = profile === 'personal' && user.server_hosted
  const roles: [Role, string][] = [['owner', 'Owner'], ['member', 'Member'], ...(helpers ? [['helper', 'Family helper'] as [Role, string]] : [])]
  const names: Record<Row, string> = {
    score: 'The security score',
    things: say('Asset Inventory', 'Things you own'),
    answers: say('Security Assessments', 'Checklist'),
    risks: say('Risk Register', 'Risks'),
    todos: say('Remediation', 'To do'),
    computers: say('Computers and domains', 'Computers, and any domains'),
    phones: 'Phones and tablets',
    accounts: 'Online accounts',
    network: 'Network',
    people: 'People, everyone’s sign-ins and the audit log',
    settings: say('Workspace settings, calendar, questionnaires and backups', 'Settings, calendar and backups'),
    private: 'Breach alerts, “I think I got hacked”, guides and reminders',
  }

  return (
    <section aria-labelledby="who-sees-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <h2 id="who-sees-heading" className="text-lg font-semibold text-white">Who can see what</h2>
      <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-400">
        You’re {user.role === 'owner' ? 'an owner' : 'a member'}. Nobody outside {say('this workspace', 'your home')} sees any of this{helpers && ', except a family helper you said yes to'}.
      </p>
      <div className="@container mt-4 overflow-hidden rounded-lg border border-slate-800">
        <table className="@max-xl:stacked-table w-full text-left text-sm">
          <caption className="sr-only">Who can see and change what</caption>
          <thead className="bg-slate-900/70 text-xs text-slate-400">
            <tr>
              <th scope="col" className="px-4 py-3 font-medium">What</th>
              {roles.map(([role, name]) => <th key={role} scope="col" className="px-4 py-3 font-medium">{name}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {ROWS.map((row) => (
              <tr key={row}>
                <th scope="row" className="px-4 py-2.5 font-medium text-white">{names[row]}</th>
                {roles.map(([role, name]) => {
                  const words = inWords(whoSeesWhat[row][role], row)
                  return <td key={role} data-label={name} className={`px-4 py-2.5 ${words === 'Nothing' ? 'text-slate-400' : 'text-slate-200'}`}>{words}</td>
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
