// Words, steps and official links for the Online accounts page. The kinds and
// answers are the server's (backend/app/online_accounts.py).

export const KINDS: Record<string, { label: string; example: string; why: string }> = {
  email: { label: 'Email', example: 'My main email', why: 'Whoever gets into your email can reset the password of almost everything else.' },
  passwords: { label: 'Password manager', example: 'My password manager', why: 'It opens all the others.' },
  apple: { label: 'Apple account', example: 'My Apple account', why: 'Your photos, backups and “Find My” are behind it.' },
  google: { label: 'Google account', example: 'My Google account', why: 'Mail, photos and your Android phone are behind it.' },
  microsoft: { label: 'Microsoft account', example: 'My Microsoft account', why: 'Your files, mail and Windows computer are behind it.' },
  bank: { label: 'Bank or money', example: 'My bank', why: 'It’s your money.' },
  carrier: { label: 'Phone company', example: 'Our phone plan', why: 'Whoever takes over your number also gets the codes that are texted to you.' },
  social: { label: 'Social media', example: 'My photo sharing', why: 'Scammers use stolen ones to ask your friends for money.' },
  shopping: { label: 'Shopping', example: 'The big online store', why: 'Your card and address are usually saved there.' },
  work: { label: 'Work or school', example: 'School portal', why: 'Other people’s data may be behind it.' },
  other: { label: 'Something else', example: 'Our photo backup', why: 'You decide whether it matters.' },
}

/** To start with: the ones that open the others. */
export const START_WITH = ['email', 'bank', 'carrier']

export const TWO_STEP: Record<string, { label: string; short: string }> = {
  app: { label: 'Yes, with an app or a prompt on my phone', short: 'Two-step: app' },
  key: { label: 'Yes, with a security key or passkey', short: 'Two-step: key or passkey' },
  text: { label: 'Yes, with a text message or call', short: 'Two-step: text message' },
  email: { label: 'Yes, with a code by email', short: 'Two-step: email' },
  on: { label: 'Yes, but I’m not sure which kind', short: 'Two-step: on' },
  no: { label: 'No', short: 'No two-step sign-in' },
  unknown: { label: 'I don’t know yet', short: 'Two-step: not checked yet' },
}
export const IMPORTANCE: Record<string, string> = { high: 'Very important', normal: 'Important', low: 'Less important' }

interface Link { label: string; url: string }
const TWO_STEP_HELP: Record<string, Link[]> = {
  apple: [{ label: 'Apple: two-factor authentication', url: 'https://support.apple.com/en-us/102660' }],
  google: [{ label: 'Google: turn on 2-Step Verification', url: 'https://support.google.com/accounts/answer/185839' }],
  microsoft: [{ label: 'Microsoft: two-step verification', url: 'https://support.microsoft.com/en-us/accounts-billing/security/how-to-use-two-step-verification-with-your-microsoft-account' }],
}
const RECOVERY_HELP: Record<string, Link[]> = {
  google: [{ label: 'Google: recovery phone and email', url: 'https://support.google.com/accounts/answer/183723' }],
}
const CODES_HELP: Record<string, Link[]> = {
  google: [{ label: 'Google: backup codes', url: 'https://support.google.com/accounts/answer/1187538' }],
}

export interface Step {
  key: 'two_step' | 'number_lock' | 'stronger' | 'recovery' | 'codes_saved' | 'review'
  title: string
  how: string[]
  links: Link[]
}

/** The part of an OnlineAccount (services/onlineAccounts.ts) that decides what's next. */
interface Shown {
  kind: string
  two_step: string
  recovery: string
  codes_saved: string
  number_lock: string
  reviewed_at: string
  unreadable: boolean
}

export const LOOK_AGAIN_DAYS = 365

const FIND_IT: Record<string, string> = {
  apple: 'On your iPhone: Settings, your name, then “Sign-In & Security”. On a Mac: System Settings, your name.',
  google: 'Open your Google Account in a browser and choose “Security”.',
  microsoft: 'Sign in at your Microsoft account in a browser and choose “Security”.',
  carrier: 'Open the phone company’s app or website and look for “Security”, “Profile” or “Account PIN”.',
}
const findIt = (kind: string) => FIND_IT[kind] ?? 'Sign in the way you always do (not through a link in a message) and look for “Security”, “Sign-in” or “Privacy”.'

/** What's left to do for one account, the most useful first. */
export function stepsFor(account: Shown, now = Date.now()): Step[] {
  if (account.unreadable) return []
  const steps: Step[] = []
  const on = !['no', 'unknown'].includes(account.two_step)
  if (!on) {
    steps.push({
      key: 'two_step', title: account.two_step === 'no' ? 'Turn on two-step sign-in' : 'Check whether two-step sign-in is on',
      how: [
        findIt(account.kind),
        'Look for “Two-step verification”, “Two-factor authentication” or “2FA”.',
        'If you can choose, take an app, a passkey or a security key. A text message is fine if that’s all there is: it’s much better than nothing.',
      ],
      links: TWO_STEP_HELP[account.kind] ?? [],
    })
  }
  // Its steps depend on the company: components/PhoneLock.tsx.
  if (account.kind === 'carrier' && account.number_lock !== 'yes') steps.push({ key: 'number_lock', title: 'Lock your number, so nobody can move it', how: [], links: [] })
  if (account.recovery !== 'yes') {
    steps.push({
      key: 'recovery', title: 'Check its recovery email and phone',
      how: [
        findIt(account.kind),
        'Is there a recovery email or phone, and can you still use both? An old number is a way in for whoever has it now.',
      ],
      links: RECOVERY_HELP[account.kind] ?? [],
    })
  }
  if (on && account.codes_saved !== 'yes') {
    steps.push({
      key: 'codes_saved', title: 'Save its recovery codes somewhere safe',
      how: [
        'Most accounts with two-step sign-in can give you codes for when your phone is gone. Look for “Backup codes” or “Recovery codes”.',
        'Print them, or keep them in your password manager. Not in Security Hub: here you only say that they’re saved.',
        'No such codes? Then make sure the recovery email and phone work, and answer yes.',
      ],
      links: CODES_HELP[account.kind] ?? [],
    })
  }
  if (account.two_step === 'text' || account.two_step === 'email') {
    steps.push({
      key: 'stronger', title: 'Nice to have: a stronger second step',
      how: [
        'A texted code can be stolen along with your phone number, and an emailed one with your email.',
        'If the account offers an app, a passkey or a security key, add that. If it doesn’t, what you have is still good.',
      ],
      links: TWO_STEP_HELP[account.kind] ?? [],
    })
  }
  if (now - new Date(account.reviewed_at).getTime() > LOOK_AGAIN_DAYS * 86_400_000) {
    steps.push({ key: 'review', title: 'Look at it again: it’s been a year', how: ['Is everything here still right? Then choose “Still right”.'], links: [] })
  }
  return steps
}

const WEIGHT: Record<string, number> = { high: 0, normal: 1, low: 2 }
const urgency = (account: Shown & { importance: string }) =>
  (account.unreadable ? 90 : account.two_step === 'no' ? 0 : account.two_step === 'unknown' ? 10 : stepsFor(account).some((step) => step.key !== 'stronger') ? 20 : 30)
  + (WEIGHT[account.importance] ?? 1)
/** What needs you most first: no two-step sign-in, on what matters most. */
export const byUrgency = <Item extends Shown & { importance: string; name: string | null; id: number }>(accounts: Item[]): Item[] =>
  [...accounts].sort((a, b) => urgency(a) - urgency(b) || (a.name ?? '').localeCompare(b.name ?? '') || a.id - b.id)

// ----------------------------------------- for "I think I got hacked" (data/badDay.ts)

/** Which of its choices each kind belongs to. */
export const BAD_DAY_ACCOUNT: Record<string, string> = {
  email: 'email', passwords: 'other', apple: 'apple', google: 'google', microsoft: 'microsoft', bank: 'bank', carrier: 'phone',
  social: 'other', shopping: 'other', work: 'other', other: 'other',
}

interface Listed { kind: string; name: string | null; importance: string; two_step: string; unreadable: boolean }
const NAMES_SHOWN = 3

/** "On your list: My bank, Our savings", or nothing. */
export function namesFor(choice: string, accounts: Listed[]): string | undefined {
  const names = accounts.filter((account) => !account.unreadable && BAD_DAY_ACCOUNT[account.kind] === choice).map((account) => account.name)
  if (!names.length) return undefined
  const more = names.length - NAMES_SHOWN
  return `On your list: ${names.slice(0, NAMES_SHOWN).join(', ')}${more > 0 ? ` and ${more} more` : ''}`
}

const MONEY_FIRST = ['bank', 'shopping']
/** The accounts to go through after a break-in: money first, then by importance, and those without two-step sign-in before others. */
export const toLookAt = <Item extends Listed>(accounts: Item[]): Item[] => {
  const rank = (account: Item) => (MONEY_FIRST.includes(account.kind) ? MONEY_FIRST.indexOf(account.kind) * 10 : 20)
    + (WEIGHT[account.importance] ?? 1) * 2 + (account.two_step === 'no' ? 0 : 1)
  return accounts.filter((account) => !account.unreadable).sort((a, b) => rank(a) - rank(b))
}
