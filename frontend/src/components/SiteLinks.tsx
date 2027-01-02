import { HELP_PATH, PRIVACY_PATH, TRUST_PATH } from '../services/api'

const LINKS = [[PRIVACY_PATH, 'Privacy'], [TRUST_PATH, 'What we can see'], [HELP_PATH, 'Help']] as const

/** At the bottom of every page, signed in or not. The page you're on isn't a link. */
export default function SiteLinks({ className = 'text-quiet underline-offset-2 hover:text-ink hover:underline' }: { className?: string }) {
  return LINKS.filter(([path]) => path !== window.location.pathname).map(([path, name], index) => (
    <span key={path}>
      {index > 0 && <span aria-hidden="true" className="text-quiet"> · </span>}
      <a href={path} className={className}>{name}</a>
    </span>
  ))
}
