// How to lock a phone number with the phone company, so nobody can move it to
// another SIM or company ("SIM swapping"). From the companies' own help pages,
// read on the date below. Menus move, so each has a link to its page.

export const PHONE_COMPANIES_CHECKED = '2026-12-31'

export interface PhoneCompany {
  label: string
  steps: string[]
  /** Who may do it, and what to know for later. */
  know: string[]
  link: { label: string; url: string }
}

export const PHONE_COMPANIES: Record<string, PhoneCompany> = {
  verizon: {
    label: 'Verizon',
    steps: [
      'In the My Verizon app, open the Me tab (on some versions: Account), then “Edit profile and settings”.',
      'Under Security, open “SIM Protection” and turn it on for every number.',
      'Go back and do the same with “Number Lock”. The two are separate: one stops SIM changes, the other stops a move to another company.',
    ],
    know: [
      'Only the account’s owner or a manager can do this.',
      'Getting a new phone or SIM later? Turn SIM Protection off first. Verizon then waits 15 minutes.',
      'With Verizon prepaid the menus are different. Their page has both.',
    ],
    link: { label: 'Verizon: SIM Protection and Number Lock', url: 'https://www.verizon.com/support/knowledge-base-309293/' },
  },
  att: {
    label: 'AT&T',
    steps: [
      'Open the AT&T app on a phone that’s on the account.',
      'Tap the person icon, scroll to “Wireless account lock”, and swipe to lock.',
      'With AT&T Prepaid: choose the number, then Profile & Settings, Account Info & Preferences, and turn on Wireless Account Lock.',
    ],
    know: [
      'Only someone with primary or secondary access can do this. It covers all the numbers on the account.',
      'Changing something on the account later? Unlock it in the same place, and lock it again after.',
    ],
    link: { label: 'AT&T: Wireless Account Lock', url: 'https://www.att.com/support/article/wireless/000102016/' },
  },
  tmobile: {
    label: 'T-Mobile',
    steps: [
      'In the T-Life app, look for Security, then “SIM Protection”, and turn it on for every number.',
      'Look for “Port Out Protection” among the add-ons of your plan, and add it to every number. It’s separate.',
      'While you’re there, check that the account has a PIN that isn’t a birthday or part of your number.',
    ],
    know: [
      'Some of this can only be done by the primary account holder.',
      'Moving to another company later? Turn these off first.',
    ],
    link: { label: 'T-Mobile: protect your account from fraud', url: 'https://www.t-mobile.com/support/plans-features/help-with-t-mobile-account-fraud' },
  },
  other: {
    label: 'Another company, or not sure',
    steps: [
      'Open the company’s app or website yourself, not from a message. Look under Security or Profile for “number lock”, “SIM protection” or “port-out protection”.',
      'Can’t find it? Call the number on your bill and ask: “Can you lock my number, so it can’t be moved to another SIM or company?”',
      'Ask for a PIN or password on the account too, and keep it in your password manager.',
    ],
    know: ['Usually only the person whose name is on the plan can do this.'],
    link: { label: 'FCC: when someone takes your phone number', url: 'https://www.fcc.gov/consumers/scam-alert/port-out-fraud-targets-your-private-accounts' },
  },
}

/** The company an account's name points at, to start with. */
export function companyFor(name: string | null | undefined): string {
  const text = (name ?? '').toLowerCase()
  if (/\bverizon\b/.test(text)) return 'verizon'
  if (/\bat ?& ?t\b|\batt\b/.test(text)) return 'att'
  if (/\bt-? ?mobile\b/.test(text)) return 'tmobile'
  return 'other'
}

interface Carrier { kind: string; number_lock: string | null; unreadable: boolean }
/** Is every phone company on the list locked? With none listed, nobody has said so. */
export function numbersLocked(accounts: Carrier[]): boolean {
  const carriers = accounts.filter((account) => account.kind === 'carrier' && !account.unreadable)
  return carriers.length > 0 && carriers.every((account) => account.number_lock === 'yes')
}
