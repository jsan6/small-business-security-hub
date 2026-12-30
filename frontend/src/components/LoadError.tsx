import { AlertTriangle, RefreshCw } from 'lucide-react'

import type { Loading } from '../utils/useLoading'

/**
 * Shown when a page's data couldn't be loaded, with a "Try again" button.
 * Nothing at all while there's no error.
 *
 * If the data had loaded before, the page may keep showing it below this: the
 * second line then says it's not fresh.
 */
export default function LoadError({
  loading,
  onRetry = loading.reload,
  showsOlderData = loading.ready,
}: {
  loading: Pick<Loading, 'ready' | 'busy' | 'error' | 'reload'>
  onRetry?: () => void
  showsOlderData?: boolean
}) {
  if (!loading.error) return null

  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-lg border border-red-400/40 bg-red-500/10 p-4 text-sm text-red-200 sm:flex-row sm:items-center print:hidden"
    >
      <AlertTriangle size={18} className="shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p>{loading.error}</p>
        {showsOlderData && <p className="mt-1 text-red-200/80">What you see below is from the last time it loaded.</p>}
      </div>
      <button
        type="button"
        onClick={onRetry}
        disabled={loading.busy}
        className="inline-flex shrink-0 items-center justify-center gap-2 self-start rounded-lg border border-red-300/50 px-4 py-2 font-medium text-red-50 hover:bg-red-500/10 disabled:opacity-60 sm:self-auto"
      >
        <RefreshCw size={15} className={loading.busy ? 'animate-spin' : ''} aria-hidden="true" />
        {loading.busy ? 'Trying…' : 'Try again'}
      </button>
    </div>
  )
}
