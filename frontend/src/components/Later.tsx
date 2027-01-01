import { Component, Suspense, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'

/** Shows `problem` in place of a part that couldn't be loaded or drawn, so the rest stays usable. */
class Otherwise extends Component<{ problem: ReactNode; children: ReactNode }, { broken: boolean }> {
  state = { broken: false }

  static getDerivedStateFromError() {
    return { broken: true }
  }

  render() {
    return this.state.broken ? this.props.problem : this.props.children
  }
}

/** The usual way out: this tab may be older than the site, and then only a fresh copy helps. */
export function PageProblem() {
  return (
    <div role="alert" className="rounded-xl border border-red-400/40 bg-red-500/10 p-6 text-sm leading-6 text-red-100">
      <p className="flex items-center gap-2 font-semibold">
        <AlertTriangle size={18} className="shrink-0" aria-hidden="true" /> This page couldn’t be opened.
      </p>
      <p className="mt-1">
        Security Hub may have been updated, or the connection dropped. Nothing you saved is lost. Load it again to
        carry on.
      </p>
      <button
        type="button"
        onClick={() => window.location.reload()}
        className="mt-4 inline-flex items-center gap-2 rounded-lg border border-red-300/50 px-4 py-2 font-medium text-red-50 hover:bg-red-500/10"
      >
        <RefreshCw size={15} aria-hidden="true" /> Load again
      </button>
    </div>
  )
}

/** Around anything from utils/parts.ts: what to show until its code is here, and if it never comes. */
export default function Later({
  waiting = <p role="status" className="py-16 text-center text-sm text-slate-400">Opening…</p>,
  problem = <PageProblem />,
  children,
}: {
  waiting?: ReactNode
  problem?: ReactNode
  children: ReactNode
}) {
  return (
    <Otherwise problem={problem}>
      <Suspense fallback={waiting}>{children}</Suspense>
    </Otherwise>
  )
}
