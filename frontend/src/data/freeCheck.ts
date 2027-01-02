// The free 2-minute check (/check): eight questions, for anyone, without an account.
// Everything happens in the browser. Nothing is sent, and nothing is kept.
// The order is the order things are fixed in: what opens the most doors comes first.
import type { WorkspaceProfile } from './controls.ts'

export type Reply = 'yes' | 'partly' | 'no' | 'unsure'
export type Replies = Partial<Record<CheckKey, Reply>>
export type CheckKey = 'email' | 'passwords' | 'updates' | 'backup' | 'lock' | 'router' | 'scams' | 'lost'

export interface CheckQuestion {
  key: CheckKey
  /** What it's about, for the list at the end. */
  name: string
  ask: Record<WorkspaceProfile, string>
  hint?: string
  /** Only where "some of them" is a real answer. */
  partly?: string
  fix: { title: string; why: string; how: string[] }
  /** The help page that says more: docs/help/<name>.md */
  help: string
  /** The line on the checklist it answers, if there is one. */
  control: Record<WorkspaceProfile, string | null>
}

export const CHECK: CheckQuestion[] = [
  {
    key: 'email', name: 'A second step for your email',
    ask: {
      personal: 'Does your main email ask for a second step when you sign in somewhere new?',
      business: 'Does everyone’s work email ask for a second step at sign-in?',
    },
    hint: 'Such as a code, or a tap on your phone.',
    fix: {
      title: 'Turn on two-step sign-in for your email',
      why: 'Whoever gets into your email can reset your other passwords.',
      how: ['Open your email’s website and go to your account’s security settings.', 'Look for “2-Step Verification” or “two-step”, and follow its steps.', 'Keep the backup codes it gives you on paper.'],
    },
    help: 'online-accounts', control: { personal: 'PA-01', business: 'AC-02' },
  },
  {
    key: 'passwords', name: 'A different password everywhere',
    ask: {
      personal: 'Does every important account have a password of its own?',
      business: 'Does every work account have a password of its own?',
    },
    hint: 'Kept in a password manager, or on paper in a safe place.', partly: 'Some of them',
    fix: {
      title: 'Give your important accounts passwords of their own',
      why: 'When one website loses your password, thieves try it everywhere else.',
      how: ['Use a password manager. Your phone and your browser have one built in.', 'Start with email, then the bank, then shops that know your card.', 'Let it make the new passwords, so there’s nothing to think up.'],
    },
    help: 'online-accounts', control: { personal: 'PA-03', business: null },
  },
  {
    key: 'updates', name: 'Automatic updates',
    ask: {
      personal: 'Do your phone and computer update by themselves?',
      business: 'Do all phones and computers used for work update by themselves?',
    },
    partly: 'Some of them',
    fix: {
      title: 'Turn on automatic updates',
      why: 'Updates close holes that criminals already know about.',
      how: ['iPhone or iPad: Settings, General, Software Update, Automatic Updates.', 'Android: search the settings for “system update”. In the Play Store, turn on automatic app updates.', 'Mac: System Settings, General, Software Update. Windows: Settings, Windows Update.'],
    },
    help: 'computers', control: { personal: 'PD-01', business: 'DV-01' },
  },
  {
    key: 'backup', name: 'A copy of your files',
    ask: {
      personal: 'If your phone or computer broke today, would you still have your photos and files?',
      business: 'If a computer broke today, would you still have the files that were on it?',
    },
    partly: 'Some of them',
    fix: {
      title: 'Start an automatic backup',
      why: 'Then a broken, lost or locked device costs you the device, not your files.',
      how: ['Phone: turn on iCloud Backup, or Google’s backup, in its settings.', 'Computer: plug in an external drive. Turn on Time Machine on a Mac, or File History on Windows.', 'Next week, open the backup and look for one recent file.'],
    },
    help: 'backups', control: { personal: 'PB-01', business: 'DP-01' },
  },
  {
    key: 'lock', name: 'A lock on your screen',
    ask: {
      personal: 'Does your phone lock itself, with a code, your fingerprint or your face?',
      business: 'Does every phone and computer used for work lock itself?',
    },
    partly: 'Some of them',
    fix: {
      title: 'Set a screen lock',
      why: 'Without one, whoever picks it up has your email, photos and payment apps.',
      how: ['Open the settings and search for “passcode”, “screen lock” or “sign-in”.', 'Choose 6 digits or more. Not a birthday, and not 123456.', 'Let it lock by itself after a minute or two.'],
    },
    help: 'phones', control: { personal: 'PD-02', business: null },
  },
  {
    key: 'router', name: 'Your router’s own password',
    ask: {
      personal: 'Has the password for your router’s settings been changed since you got it?',
      business: 'Has the password for the router’s settings been changed since you got it?',
    },
    hint: 'Not the Wi-Fi password. The one that opens its app or settings page.',
    fix: {
      title: 'Change your router’s admin password',
      why: 'The one it came with can be easy to look up or guess.',
      how: ['Look on the sticker on the router for its app, or its address and password.', 'Open it, and find “admin password” or “router password”.', 'Choose a new one and keep it with your other passwords. Update the router while you’re there.'],
    },
    help: 'network', control: { personal: 'PH-01', business: null },
  },
  {
    key: 'scams', name: 'Checking urgent messages',
    ask: {
      personal: 'When an urgent message asks for money or a code, do you check it another way first?',
      business: 'When an urgent message asks for a payment, does everyone check it another way first?',
    },
    hint: 'Such as calling a number you already had.', partly: 'Not always',
    fix: {
      title: 'Agree on one rule for urgent messages',
      why: 'Scams work by hurrying you. A call to a number you already have takes the hurry out.',
      how: ['Never use the link or number in the message itself.', 'Call the number on your card, on a bill or in your contacts.', 'Tell your family or colleagues the same rule. Nobody gets in trouble for checking.'],
    },
    help: 'hacked', control: { personal: 'PS-01', business: null },
  },
  {
    key: 'lost', name: 'A lost phone',
    ask: {
      personal: 'Could you find, lock or erase your phone if you lost it?',
      business: 'Could you find, lock or erase a work phone or laptop if it got lost?',
    },
    fix: {
      title: 'Turn on finding a lost phone',
      why: 'Then you can lock or erase it from another device.',
      how: ['iPhone: Settings, your name, Find My.', 'Android: search the settings for “find my device”.', 'Try it once from a computer, so you know how it works.'],
    },
    help: 'phones', control: { personal: 'PD-04', business: null },
  },
]

/** At most three, the most important first. */
export function topFixes(replies: Replies): CheckQuestion[] {
  return CHECK.filter(({ key }) => replies[key] && replies[key] !== 'yes').slice(0, 3)
}

export const inGoodShape = (replies: Replies) => CHECK.filter(({ key }) => replies[key] === 'yes').length

export interface Carried { about: WorkspaceProfile; replies: Replies }

/** What can go on the new checklist. "I'm not sure" isn't an answer, and some questions have no line there. */
export function forChecklist({ about, replies }: Carried) {
  const status = { yes: 'in_place', partly: 'needs_improvement', no: 'not_in_place' } as const
  return CHECK.flatMap(({ key, control }) => {
    const [reply, line] = [replies[key], control[about]]
    return reply && reply !== 'unsure' && line ? [{ control: line, status: status[reply] }] : []
  })
}
