import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'

/** Nothing here yet: says what will be here, and has the first step. */
export function EmptyState({ icon: Icon, title, children, action }: {
  icon: LucideIcon
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center px-5 py-10 text-center">
      <span className="flex size-12 items-center justify-center rounded-full bg-accent-soft text-link">
        <Icon size={22} aria-hidden="true" />
      </span>
      <p className="mt-4 font-semibold text-ink">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm leading-6 text-body">{children}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-3">{action}</div>}
    </div>
  )
}

/** While something loads: what it is, in words, and the shape of a page so nothing jumps when it's here. */
export function LoadingState({ children = 'Loading…', lines = 3 }: { children?: ReactNode; lines?: number }) {
  return (
    <div className="py-6">
      <p role="status" className="text-sm text-quiet">{children}</p>
      <div aria-hidden="true" className="mt-4 space-y-3 motion-safe:animate-pulse">
        {Array.from({ length: lines }, (_, i) => <div key={i} className="h-16 rounded-xl bg-raised" />)}
      </div>
    </div>
  )
}
