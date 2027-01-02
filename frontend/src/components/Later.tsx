import { Component, Suspense, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'

import { LoadingState } from './States'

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
    <div role="alert" className="rounded-xl border border-bad-line bg-bad-soft p-6 text-sm leading-6 text-ink">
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
        className="btn btn-quiet mt-4"
      >
        <RefreshCw size={15} aria-hidden="true" /> Load again
      </button>
    </div>
  )
}

/** Around anything from utils/parts.ts: what to show until its code is here, and if it never comes. */
export default function Later({
  waiting = <LoadingState>Opening…</LoadingState>,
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
