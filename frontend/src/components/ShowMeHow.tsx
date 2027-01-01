import { ChevronRight, ExternalLink } from 'lucide-react'
import { HOW_TO, HOW_TO_CHECKED } from '../data/howTo'

/** Folded-away steps for one checklist item. Nothing for a custom item: we have none. */
export default function ShowMeHow({ controlKey, title }: { controlKey: string; title: string }) {
  const howTo = HOW_TO[controlKey]
  if (!howTo) return null

  return (
    <details className="group mt-2 text-sm">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded font-medium text-cyan-300 hover:underline [&::-webkit-details-marker]:hidden">
        <ChevronRight size={15} className="transition-transform group-open:rotate-90" aria-hidden="true" />
        Show me how<span className="sr-only">: {title}</span>
      </summary>
      <div className="mt-2 rounded-lg border border-slate-700 bg-slate-950/60 p-4 leading-6 text-slate-300">
        <ol className="list-decimal space-y-2 pl-5 marker:text-slate-500">
          {howTo.steps.map((step) => (
            <li key={step.text}>
              {step.on && <strong className="font-semibold text-white">{step.on}: </strong>}
              {step.text}
            </li>
          ))}
        </ol>
        <p className="mt-4 text-xs font-semibold text-slate-400">Official help (opens in a new tab)</p>
        <ul className="mt-1 space-y-1">
          {howTo.links.map((link) => (
            <li key={link.url}>
              <a href={link.url} target="_blank" rel="noopener noreferrer"
                className="inline-flex items-start gap-1.5 text-cyan-300 hover:underline">
                {link.label} <ExternalLink size={13} className="mt-1.5 shrink-0" aria-hidden="true" />
              </a>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs leading-5 text-slate-400">
          Steps last checked in {HOW_TO_CHECKED}. Menus move, so look for the setting’s name.
        </p>
      </div>
    </details>
  )
}
