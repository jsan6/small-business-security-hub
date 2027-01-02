// Counts how often pages and a few buttons are used, for this workspace's own owners
// (backend/app/usage.py, where the same list is). A name from this list is all that's
// sent: never who, or what anyone typed. Not in the list on purpose: "I think I got
// hacked" and the guides, which are private even from the owners.
import { sendPageUse } from '../services/api'

/** What the owner reads on the Account page. Pages are the menu's own names. */
export const PAGE_USES = {
  overview: 'Overview',
  network: 'Network',
  things: 'Things you own',
  accounts: 'Online accounts',
  devices: 'Device checks',
  domains: 'Domain check',
  checklist: 'Checklist',
  risks: 'Risks',
  todo: 'To do',
  reports: 'Reports',
  audit_log: 'Audit log',
  account: 'Account',
  'button:add': '“Add something”',
  'button:print_report': '“Print” on a report',
  'button:month_in_review': 'The month in review',
  'button:help': '“Help with this page”',
  'button:tell_us': '“Tell us”',
}
export type PageUse = keyof typeof PAGE_USES

/** The pages by the name the app knows them by (App.tsx). */
const PAGES: Record<string, PageUse> = {
  Overview: 'overview', Network: 'network', 'Asset Inventory': 'things', 'Online accounts': 'accounts', Devices: 'devices',
  'Domain check': 'domains', 'Security Assessments': 'checklist', 'Risk Register': 'risks', Remediation: 'todo',
  Reports: 'reports', 'Audit Log': 'audit_log', Account: 'account',
}

// Off until the workspace says it's on.
let counting = false
export function setCounting(on: boolean) {
  counting = on
}
export function countUse(use: PageUse) {
  if (counting) sendPageUse(use)
}
export function countPage(page: string) {
  if (Object.hasOwn(PAGES, page)) countUse(PAGES[page])
}
