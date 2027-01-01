// Why a step of this level comes first. The order itself is the server's: docs/next-step-order.md.
import type { ReminderPage } from '../services/api'
import type { StepLevel } from '../services/nextStep'

export const WHY_FIRST: Record<StepLevel, string> = {
  now: 'This comes first because someone may be busy with it right now.',
  open: 'This comes first because it stands open until it’s done.',
  first: 'This comes first because one checked device says more than any question.',
  accounts: 'This comes first because one stolen password would be enough to get in.',
  router: 'This comes first because everything on your network is behind your router.',
  late: 'This comes first because its date has passed.',
  repair: 'This comes first because nothing more urgent is waiting.',
  gaps: 'This comes first because you said it isn’t done, and there’s no plan for it yet.',
  questions: 'This comes first because we can only suggest what we know about.',
  soon: 'Nothing is urgent. This is the next thing that could become a problem.',
  network: 'Nothing is urgent, so this is a good moment to look around.',
  small: 'Nothing is urgent. This is a small thing worth doing.',
}

/** Answered or fixed, not put off. */
export const CANT_WAIT: ReadonlySet<StepLevel> = new Set(['now', 'open'])

/** The places a step or a reminder can open, as its button names them. */
export const PAGE_LABELS: Record<ReminderPage, string> = {
  Remediation: 'Remediation',
  'Risk Register': 'Risk Register',
  'Security Assessments': 'Security Assessments',
  Account: 'Backups',
  Devices: 'Devices',
  Wrapped: 'your month in security',
  'Domain check': 'Domain check',
  'Two-step sign-in': 'Two-step sign-in',
  'Change password': 'Change password',
  'Your email address': 'Your email address',
  Overview: 'Overview',
  'Online accounts': 'Online accounts',
  'Family helper': 'your helpers',
  Guides: 'Guides',
  Network: 'Network',
}
