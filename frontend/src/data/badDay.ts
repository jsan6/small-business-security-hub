// "I think I got hacked": what to do, as data. Three questions pick the steps,
// and the most urgent come first: money, then email, then the phone number,
// then everything else (docs/plans/bad-day-mode.md).
//
// The rules here, all checked by tests/badDay.test.ts:
// - Links go only to OFFICIAL_SITES. Open each one again before changing
//   BAD_DAY_CHECKED.
// - Never a phone number. They change, and fake ones are a common scam.
// - Never "you're safe": this page can't know that.
// - Step ids are saved with people's progress, so don't reuse or rename them.

/** When someone last opened every link below. */
export const BAD_DAY_CHECKED = '2026-12-30'
const LINKS_GOOD_FOR_DAYS = 180

export const OFFICIAL_SITES = [
  'support.apple.com', 'support.google.com', 'support.microsoft.com',
  'reportfraud.ftc.gov', 'www.identitytheft.gov', 'www.fcc.gov', 'www.cisa.gov',
]

export interface OfficialLink {
  label: string
  url: string
  /** A United States government page: hidden for people somewhere else. */
  us?: boolean
}

const LINKS = {
  appleHacked: { label: 'Apple: if your account has been compromised', url: 'https://support.apple.com/en-us/102560' },
  appleForgot: { label: 'Apple: if you can’t sign in to your account', url: 'https://support.apple.com/en-us/102656' },
  googleHacked: { label: 'Google: secure a hacked account', url: 'https://support.google.com/accounts/answer/6294825' },
  microsoftHacked: { label: 'Microsoft: recover a hacked account', url: 'https://support.microsoft.com/en-us/accounts-billing/manage/how-to-recover-a-hacked-or-compromised-microsoft-account' },
  lostIphone: { label: 'Apple: find a lost iPhone or iPad', url: 'https://support.apple.com/en-us/101593' },
  lostMac: { label: 'Apple: if your Mac is lost or stolen', url: 'https://support.apple.com/en-us/102481' },
  lostAndroid: { label: 'Google: find, secure or erase an Android phone', url: 'https://support.google.com/android/answer/6160491' },
  lostWindows: { label: 'Microsoft: find and lock a Windows computer', url: 'https://support.microsoft.com/en-us/accounts-billing/security/find-and-lock-a-lost-windows-device' },
  reportFraud: { label: 'FTC: report fraud', url: 'https://reportfraud.ftc.gov/', us: true },
  identityTheft: { label: 'IdentityTheft.gov: if someone uses your identity', url: 'https://www.identitytheft.gov/', us: true },
  phoneNumber: { label: 'FCC: when someone takes your phone number', url: 'https://www.fcc.gov/consumers/scam-alert/port-out-fraud-targets-your-private-accounts', us: true },
  ransomware: { label: 'CISA: I’ve been hit by ransomware', url: 'https://www.cisa.gov/stopransomware/ive-been-hit-ransomware', us: true },
} satisfies Record<string, OfficialLink>

/** For the sheet to print (EmergencySheet.tsx). */
export const RECOVERY_PAGES: OfficialLink[] = [LINKS.appleForgot, LINKS.googleHacked, LINKS.microsoftHacked]

// ----------------------------------------- the questions

export const HAPPENED = {
  signin: 'I got a strange sign-in alert',
  email: 'Someone got into my email',
  money: 'Money is missing',
  device: 'My phone or computer is lost or stolen',
  clicked: 'I clicked something bad',
  code: 'I gave a code or password to someone',
  files: 'A message says my files are locked',
  unsure: 'I’m not sure',
} as const
export type Happened = keyof typeof HAPPENED

export const ACCOUNTS = {
  email: 'My email',
  bank: 'My bank, or a payment app',
  apple: 'Apple',
  google: 'Google or Gmail',
  microsoft: 'Microsoft or Outlook',
  hub: 'Security Hub',
  phone: 'My phone company',
  other: 'Something else',
} as const
export type Account = keyof typeof ACCOUNTS

export type CanSignIn = 'yes' | 'no' | 'unknown'
export const CAN_SIGN_IN: Record<CanSignIn, string> = { yes: 'Yes', no: 'No', unknown: 'I don’t know' }

export interface Answers {
  happened: Happened[]
  accounts: Account[]
  canSignIn?: CanSignIn
}

/** Which accounts to offer, or none if it doesn't matter for this. */
export function accountChoices(happened: Happened[]): Account[] {
  if (happened.includes('signin') || happened.includes('code')) return Object.keys(ACCOUNTS) as Account[]
  if (happened.includes('email')) return ['google', 'apple', 'microsoft', 'other']
  return []
}

/** These have steps of their own. */
const NOT_ONLINE: Account[] = ['bank', 'phone', 'hub']

/** Only asked where the answer changes the steps. */
export function asksCanSignIn(accounts: Account[]) {
  return accounts.some((account) => !NOT_ONLINE.includes(account))
}

// ----------------------------------------- the steps

export interface Step {
  id: string
  title: string
  how: string[]
  links?: OfficialLink[]
  /** `bank` goes before everything else, and `last` after it. */
  when?: 'bank' | 'last'
  /** What to say instead when you're signed in, where it can be done right here. */
  howHere?: string[]
  /** Only when you're signed in. */
  onlyHere?: boolean
}

const CALL_BANK: Step = {
  id: 'bank-call',
  when: 'bank',
  title: 'Call your bank now',
  how: [
    'Use the number on the back of your card, in the bank’s own app, or on a bill. Don’t use one from a message, a call or a search result.',
    'Ask them to stop the card, account or payment.',
    'Used a payment app? Contact the company through its own app too.',
  ],
}

const BANK_PASSWORD: Step = {
  id: 'bank-password',
  title: 'Change your bank password',
  how: ['Do it in the bank’s own app or website, on a device you trust.'],
}

const NAMED = ['google', 'apple', 'microsoft'] as const
const MAKER_LINKS = { google: [LINKS.googleHacked], apple: [LINKS.appleHacked, LINKS.appleForgot], microsoft: [LINKS.microsoftHacked] }

function makerLinks(accounts: Account[]): OfficialLink[] {
  const named = NAMED.filter((maker) => accounts.includes(maker))
  // Email with nobody named could be any of them.
  return (named.length ? named : accounts.includes('email') ? NAMED : []).flatMap((maker) => MAKER_LINKS[maker])
}

function getBackIn(accounts: Account[], canSignIn?: CanSignIn): Step[] {
  if (canSignIn === 'yes') return []
  return [{
    id: 'account-recover',
    title: canSignIn === 'no' ? 'Get back into your account' : 'Try to sign in',
    how: [
      ...(canSignIn === 'no' ? [] : ['If it works, go to the next step.']),
      'Can’t get in? Use the company’s own recovery page. It can take a few days, so start now.',
      'Nobody real will ask you to pay to get an account back.',
    ],
    links: makerLinks(accounts),
  }]
}

const accountPassword = (accounts: Account[]): Step => ({
  id: 'account-password',
  title: 'Change that account’s password',
  how: [
    'Choose a new password that you don’t use anywhere else.',
    'Then look for “devices” or “sessions” in the account’s security settings, and sign out everything you don’t know.',
  ],
  links: makerLinks(accounts),
})

const ACCOUNT_TWO_STEP: Step = {
  id: 'account-two-step',
  title: 'Turn on two-step sign-in there',
  how: [
    'A stolen password isn’t enough then. Look for “two-step” or “two-factor” in the security settings.',
    'Never read a code out to someone who calls or writes to you.',
  ],
}

const HUB_SIGN_OUT: Step = {
  id: 'hub-signout',
  onlyHere: true,
  title: 'Sign out of Security Hub everywhere else',
  how: ['This ends every other session of your account. This browser stays signed in.'],
}

const HUB_SIGNINS: Step = {
  id: 'hub-signins',
  title: 'Look at your recent Security Hub sign-ins',
  how: ['They’re on the Account page. Look for a device, place or time you don’t recognize.'],
  howHere: ['Look for a device, place or time you don’t recognize.'],
}

const HUB_STEPS: Step[] = [
  HUB_SIGN_OUT,
  {
    id: 'hub-password',
    title: 'Change your Security Hub password',
    howHere: ['Choose one that you don’t use anywhere else.'],
    how: [
      'Sign in, open Account, and choose Change password. That also signs out every other device.',
      'Can’t sign in? Choose “Forgot your password?” on the sign-in page, or ask an owner of your workspace.',
    ],
  },
  HUB_SIGNINS,
  {
    id: 'hub-two-step',
    title: 'Check two-step sign-in in Security Hub',
    how: ['On the Account page, it should say that it’s on.'],
    howHere: ['With it on, a stolen password isn’t enough to get in.'],
  },
]

const CALL_PHONE_COMPANY: Step = {
  id: 'phone-company',
  title: 'Call your phone company',
  how: [
    'Use the number on a bill or in its app. If your own phone has no signal, use someone else’s.',
    'Ask if someone tried to move your number or get a new SIM, and to put a PIN on your account.',
  ],
  links: [LINKS.phoneNumber],
}

const PHONE_PASSWORD: Step = {
  id: 'phone-password',
  title: 'Change your phone company password',
  how: ['Then nobody can move your number by signing in as you.'],
}

const EMAIL_PASSWORD: Step = {
  id: 'email-password',
  title: 'Change your email password',
  how: ['Whoever can read your email can reset most of your other passwords. Do it on a device you trust.'],
}

type Path = (answers: Answers) => Step[]

function accountSteps({ accounts, canSignIn }: Answers): Step[] {
  const online = accounts.filter((account) => !NOT_ONLINE.includes(account))
  return [
    ...(accounts.includes('bank') ? [CALL_BANK, BANK_PASSWORD] : []),
    ...(accounts.includes('phone') ? [CALL_PHONE_COMPANY, PHONE_PASSWORD] : []),
    ...(accounts.includes('hub') ? HUB_STEPS : []),
    ...(online.length ? [...getBackIn(online, canSignIn), accountPassword(online), ACCOUNT_TWO_STEP] : []),
  ]
}

/** An alert from Security Hub itself, so there's no other site to look at first. */
const onlyHub = ({ accounts }: Answers) => accounts.length === 1 && accounts[0] === 'hub'

const PATHS: Record<Happened, Path> = {
  money: () => [
    CALL_BANK,
    {
      id: 'money-notes',
      title: 'Write down what’s missing',
      how: ['How much, when, and what the payment says. Your bank and the police will ask.', 'Keep messages from the scammer. Don’t delete them.'],
    },
    BANK_PASSWORD,
    EMAIL_PASSWORD,
    {
      id: 'money-report',
      when: 'last',
      title: 'Report it',
      how: ['Tell the police, and keep the report number. Your bank may ask for it.', 'Someone who says they can get your money back for a fee is another scam.'],
      links: [LINKS.reportFraud, LINKS.identityTheft],
    },
  ],

  email: ({ accounts, canSignIn }) => [
    ...getBackIn(accounts, canSignIn),
    {
      id: 'email-secure',
      title: 'Change your email password',
      how: ['Choose a new one that you don’t use anywhere else.', 'Then sign out every other device in the account’s security settings.'],
      links: makerLinks(accounts),
    },
    {
      id: 'email-rules',
      title: 'Look for what they left behind',
      how: [
        'In the email settings, remove any forwarding address or rule that you didn’t make. It could still send them your mail.',
        'In the account settings, remove any recovery phone, recovery email or device that isn’t yours.',
      ],
    },
    ACCOUNT_TWO_STEP,
    HUB_SIGN_OUT,
    {
      id: 'email-others',
      title: 'Then the accounts that use this email',
      how: ['Change those passwords too. Start with your bank, then shops that have your card, then the rest.', 'Tell people you know that messages from you may not be real.'],
    },
  ],

  code: (answers) => [
    ...accountSteps(answers),
    {
      id: 'code-same',
      title: 'Used the same password somewhere else?',
      how: ['Change it there too. People who steal passwords try them everywhere.'],
    },
  ],

  signin: (answers) => onlyHub(answers) ? accountSteps(answers) : [
    {
      id: 'alert-links',
      title: 'Don’t use the links in the alert',
      how: ['Fake alerts look real. Open the website or app yourself instead, the way you normally do.'],
    },
    {
      id: 'alert-look',
      title: 'Look at the recent sign-ins there',
      how: ['Look under “security” or “recent activity”. Was it you, on another phone, or with a VPN?', 'If everything there is yours, you can skip the steps about that account.'],
    },
    ...accountSteps(answers),
  ],

  device: () => [
    {
      id: 'device-lost',
      title: 'Mark it as lost',
      how: ['Use another phone or computer. This locks it, and can show a message to whoever finds it.', 'Don’t go alone to get a stolen device back.'],
      links: [LINKS.lostIphone, LINKS.lostMac, LINKS.lostAndroid, LINKS.lostWindows],
    },
    {
      id: 'device-sim',
      title: 'Was it a phone? Call your phone company',
      how: ['Ask them to stop the SIM, so nobody gets your calls and codes.', 'The number is on a bill or on their website. Use someone else’s phone.'],
    },
    EMAIL_PASSWORD,
    {
      id: 'device-hub',
      title: 'Sign it out of Security Hub',
      how: ['Change your Security Hub password. That signs out every other device.', 'If the device won’t come back, remove it from Security Hub too.'],
      howHere: ['This ends every other session of your account. This browser stays signed in.', 'If the device won’t come back, remove it from Security Hub too.'],
    },
    {
      id: 'device-erase',
      title: 'Erase it only if you’re sure',
      how: ['After that, you may not be able to find it on the map any more. Erasing can’t be undone.', 'The page for marking it as lost also shows how to erase it.'],
    },
    {
      id: 'device-police',
      when: 'last',
      title: 'Stolen? Tell the police',
      how: ['They may ask for the serial number. It’s on the box or the receipt.', 'Keep the report number for your insurance.'],
    },
  ],

  clicked: () => [
    {
      ...CALL_BANK,
      id: 'clicked-card',
      title: 'Did you type card or bank details? Call your bank',
    },
    {
      id: 'clicked-password',
      title: 'Did you type a password? Change it',
      how: ['Do it on another device. If you use the same password somewhere else, change it there too.'],
    },
    {
      id: 'clicked-install',
      title: 'Did you install something, or let someone control the computer?',
      how: ['Turn off its Wi-Fi and unplug its network cable. Remove what you installed.', 'Then run a full virus scan, or ask someone you trust to look at it.', 'Don’t use it for your bank or email until that’s done.'],
    },
    {
      id: 'clicked-update',
      title: 'None of these? Update your browser and your device',
      how: ['Then watch for strange sign-in alerts and payments over the next few weeks.'],
    },
  ],

  files: () => [
    {
      id: 'files-disconnect',
      title: 'Disconnect that computer, and leave it on',
      how: ['Turn off its Wi-Fi and unplug its network cable, so it can’t spread.', 'Leave it switched on. An expert may be able to use what’s in its memory.'],
    },
    {
      id: 'files-photo',
      title: 'Take a photo of the message',
      how: ['Use your phone. It helps an expert see which kind it is.'],
    },
    {
      id: 'files-backups',
      title: 'Unplug your backup drives',
      how: ['If a backup isn’t locked yet, this keeps it that way. Don’t plug it into that computer again.'],
    },
    {
      id: 'files-tell',
      title: 'At work? Tell whoever is in charge, by phone',
      how: ['Don’t write about it in work email or chat. The attacker may be reading them.'],
    },
    {
      id: 'files-help',
      title: 'Get expert help before you change anything',
      how: ['Ask an IT professional, or your insurance if it covers this. Tell the police.', 'Don’t erase the computer yet.'],
      links: [LINKS.ransomware],
    },
  ],

  unsure: () => [
    {
      ...HUB_SIGNINS,
      title: 'Look at your recent sign-ins here',
      how: ['Sign in to Security Hub and open Account. Look for a device, place or time you don’t recognize.'],
    },
    {
      id: 'unsure-email',
      title: 'Look at your email account’s sign-ins',
      how: ['Open its security settings yourself, not from a link. Look for devices you don’t know.', 'Also look for password reset messages that you didn’t ask for.'],
      links: makerLinks(['email']),
    },
    {
      id: 'unsure-bank',
      title: 'Look at your bank account and cards',
      how: ['Look for payments you don’t recognize. Small ones count too: thieves often try a small amount first.'],
    },
    {
      id: 'unsure-found',
      title: 'Did you find something strange?',
      how: ['Then choose “Change my answers” below, and pick what fits.', 'Found nothing? That’s good, but it only covers the places you looked.'],
    },
  ],
}

/** Most urgent first, whatever order they were chosen in. */
const URGENCY: Happened[] = ['money', 'email', 'code', 'signin', 'device', 'files', 'clicked', 'unsure']

const PLACE = { bank: 0, normal: 1, last: 2 }
/** Two paths can ask for the same thing in other words. These are left out if the other one is there. */
const COVERED_BY: Record<string, string> = { 'clicked-card': 'bank-call', 'email-password': 'email-secure' }

/** The steps for these answers, in the order to do them. `here`: signed in to Security Hub. */
export function stepsFor(answers: Answers, here = false): Step[] {
  const all = URGENCY.filter((what) => answers.happened.includes(what)).flatMap((what) => PATHS[what](answers))
    .filter((step) => here || !step.onlyHere)
    .map((step) => (here && step.howHere ? { ...step, how: step.howHere } : step))
  const ids = new Set(all.map((step) => step.id))
  const once = all.filter((step, index) =>
    all.findIndex((other) => other.id === step.id) === index && !ids.has(COVERED_BY[step.id]))
  const place = (step: Step) => PLACE[step.when ?? 'normal']
  return once.sort((a, b) => place(a) - place(b)) // keeps the order within each place
}

export function linksFor(step: Step, inUS: boolean) {
  return (step.links ?? []).filter((link) => inUS || !link.us)
}

/** Links not opened for this long may have moved. */
export function linksMayBeOld(now = new Date()) {
  return now.getTime() - Date.parse(BAD_DAY_CHECKED) > LINKS_GOOD_FOR_DAYS * 86_400_000
}
