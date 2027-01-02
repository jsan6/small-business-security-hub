import type { ReactNode } from 'react'

/** The top of every page: its name, one or two sentences, and at most one main button. */
export default function PageHeader({ title, children, actions, id }: {
  title: string
  children?: ReactNode
  actions?: ReactNode
  /** For a page that puts the focus on its name. */
  id?: string
}) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <h1 id={id} tabIndex={id ? -1 : undefined} className="text-2xl font-semibold tracking-tight text-ink outline-none sm:text-3xl">{title}</h1>
        {children && <div className="mt-2 max-w-2xl text-sm leading-6 text-body">{children}</div>}
      </div>
      {actions && <div className="flex shrink-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:justify-end">{actions}</div>}
    </div>
  )
}
