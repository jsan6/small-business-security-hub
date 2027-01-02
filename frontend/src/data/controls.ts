// Baseline control checklists, one per workspace profile. Assessments are
// matched to controls by control_key; keys not on the workspace's checklist
// appear under "Custom controls", except keys from the other checklist,
// which are kept but hidden (they return if the workspace switches back).
//
// The keys are repeated in backend/app/score.py (BUSINESS_CONTROL_KEYS and
// PERSONAL_CONTROL_KEYS), in the same order; tests/test_score.py checks.

export interface ControlCategory {
  prefix: string
  name: string
}

export interface Control {
  key: string
  title: string
  guidance: string
}

export type WorkspaceProfile = 'personal' | 'business'

// Business or team: grouped by the categories in docs/PRODUCT-BRIEF.md.
export const BUSINESS_CATEGORIES: ControlCategory[] = [
  { prefix: 'AC', name: 'Signing in and access' },
  { prefix: 'DV', name: 'Devices and updates' },
  { prefix: 'DP', name: 'Files and backups' },
  { prefix: 'EM', name: 'Email and scams' },
  { prefix: 'NW', name: 'Wi-Fi and working from elsewhere' },
  { prefix: 'IR', name: 'If something goes wrong' },
  { prefix: 'VC', name: 'Suppliers and online services' },
]

export const CUSTOM_CATEGORY = 'Your own items'

export const BUSINESS_CONTROLS: Control[] = [
  // Signing in and access
  {
    key: 'AC-01',
    title: 'Admin accounts use two-step sign-in',
    guidance:
      'The accounts that can change everything, for email, online services and devices, ask for a code, an app or a security key as well as the password. Also called MFA or 2FA.',
  },
  {
    key: 'AC-02',
    title: 'All staff accounts use two-step sign-in',
    guidance:
      'Everyone’s sign-in to email and the main work apps asks for a second step after the password.',
  },
  {
    key: 'AC-03',
    title: 'Access is removed when someone leaves',
    guidance:
      'There’s a written step for it: accounts are switched off and devices handed back by the last day.',
  },
  {
    key: 'AC-04',
    title: 'Only people who need admin rights have them',
    guidance:
      'Everyone works with a normal account day to day. A short list of people are admins, and someone checks the list now and then.',
  },

  // Devices and updates
  {
    key: 'DV-01',
    title: 'Computers and phones update automatically',
    guidance:
      'Security updates install by themselves, or within 14 days.',
  },
  {
    key: 'DV-02',
    title: 'Device storage is encrypted',
    guidance:
      'BitLocker (Windows), FileVault (Mac) or the phone’s own encryption is on for every device with work files. A thief then can’t read them.',
  },
  {
    key: 'DV-03',
    title: 'Every computer has malware protection',
    guidance:
      'The built-in protection, or another product, is switched on and working on every computer.',
  },
  {
    key: 'DV-04',
    title: 'Devices that no longer get updates are replaced',
    guidance:
      'No work device runs a system that has stopped getting security updates.',
  },

  // Files and backups
  {
    key: 'DP-01',
    title: 'Important files back up automatically',
    guidance:
      'The files and systems you can’t work without are copied on a schedule, without anyone having to remember.',
  },
  {
    key: 'DP-02',
    title: 'One backup is out of reach of an attack',
    guidance:
      'At least one copy is kept unplugged, or can’t be changed or deleted, so ransomware on your network can’t lock it too.',
  },
  {
    key: 'DP-03',
    title: 'You’ve tried getting files back from a backup',
    guidance:
      'Someone tried it in the last 12 months and wrote down how it went.',
  },

  // Email and scams
  {
    key: 'EM-01',
    title: 'Email filters catch spam and malware',
    guidance:
      'Your email provider’s protection against spam, scams and bad attachments is switched on.',
  },
  {
    key: 'EM-02',
    title: 'Your domain is protected against fake email',
    guidance:
      'SPF, DKIM and DMARC are set up. They help other email services spot messages that only pretend to come from you.',
  },
  {
    key: 'EM-03',
    title: 'Staff learn to spot scam messages',
    guidance:
      'Everyone practises it at least once a year, and knows who to tell.',
  },

  // Wi-Fi and working from elsewhere
  {
    key: 'NW-01',
    title: 'The router and firewall get updates',
    guidance:
      'They install the maker’s updates, and the password they came with has been changed.',
  },
  {
    key: 'NW-02',
    title: 'Guests have their own Wi-Fi',
    guidance:
      'Visitors and personal devices are on a separate network from work computers and servers.',
  },
  {
    key: 'NW-03',
    title: 'Working from elsewhere needs two-step sign-in',
    guidance:
      'VPN, remote desktop and similar tools ask for a second step after the password.',
  },

  // If something goes wrong
  {
    key: 'IR-01',
    title: 'Staff know who to call',
    guidance:
      'There’s a list with your IT help, insurer and bank, it’s still right, and people know where it is.',
  },
  {
    key: 'IR-02',
    title: 'There’s a short plan for a bad day',
    guidance:
      'One page with the first steps for a lost device, a hacked account and ransomware.',
  },

  // Suppliers and online services
  {
    key: 'VC-01',
    title: 'There’s a list of important suppliers and online services',
    guidance:
      'It says which ones hold your business’s information, and who looks after each one.',
  },
  {
    key: 'VC-02',
    title: 'Someone checks what suppliers can get into',
    guidance:
      'At least once a year you go through the accounts that IT companies and other suppliers have with you.',
  },
]

// One person or a household: the basics that protect personal accounts,
// devices and files.
export const PERSONAL_CATEGORIES: ControlCategory[] = [
  { prefix: 'PA', name: 'Accounts and passwords' },
  { prefix: 'PD', name: 'Phones and computers' },
  { prefix: 'PB', name: 'Backups of photos and files' },
  { prefix: 'PS', name: 'Scams and fraud' },
  { prefix: 'PH', name: 'Home Wi-Fi' },
  { prefix: 'PR', name: 'If something goes wrong' },
]

export const PERSONAL_CONTROLS: Control[] = [
  // Accounts and passwords
  {
    key: 'PA-01',
    title: 'Your main email account uses two-step sign-in',
    guidance:
      'Signing in on a new device needs a code, an app prompt or a security key as well as your password. Do this first: your email can reset the passwords of almost everything else.',
  },
  {
    key: 'PA-02',
    title: 'Banking, payment and shopping accounts use two-step sign-in',
    guidance:
      'Turn it on for your bank, card, PayPal-style and big shopping accounts, and anywhere your card details are saved.',
  },
  {
    key: 'PA-03',
    title: 'Every important account has its own password, kept in a password manager',
    guidance:
      'No password is used on more than one account. A password manager (built into your phone or browser, or a separate app) remembers them so you don’t have to.',
  },
  {
    key: 'PA-04',
    title: 'The ways back into your accounts still work',
    guidance:
      'Your main accounts have your current phone number and a backup email, and any backup codes are saved somewhere safe that isn’t the account itself.',
  },

  // Phones and computers
  {
    key: 'PD-01',
    title: 'Phones, tablets and computers update automatically',
    guidance:
      'Automatic updates are on for the system and apps, and nothing has been waiting more than two weeks to restart. Devices too old to get updates are replaced or kept off sensitive accounts.',
  },
  {
    key: 'PD-02',
    title: 'Every device locks with a PIN, password, fingerprint or face',
    guidance: 'Screens lock by themselves after a few minutes. Avoid short PINs like 1234 or a birth year.',
  },
  {
    key: 'PD-03',
    title: 'Device storage is encrypted',
    guidance:
      'Most phones do this once a screen lock is set. On computers, turn on FileVault (Mac) or BitLocker or Device Encryption (Windows), and keep the recovery key somewhere safe.',
  },
  {
    key: 'PD-04',
    title: 'A lost phone or laptop can be found and erased remotely',
    guidance: 'Find My (Apple) or Find My Device (Google, Microsoft) is turned on, and you know how to use it from someone else’s device.',
  },

  // Backups
  {
    key: 'PB-01',
    title: 'Photos and important files back up automatically',
    guidance:
      'Phones back up to the cloud, and computers back up to the cloud or an external drive, without you having to remember.',
  },
  {
    key: 'PB-02',
    title: 'There is a second copy somewhere separate',
    guidance:
      'An external drive kept unplugged, or a second service, holds a copy you’d still have if your main account were locked or your files were encrypted by ransomware.',
  },
  {
    key: 'PB-03',
    title: 'You’ve tried getting a file back from your backup',
    guidance: 'Restoring one photo or document proves the backup works before you need it.',
  },

  // Scams and fraud
  {
    key: 'PS-01',
    title: 'You check unexpected requests before acting on them',
    guidance:
      'Urgent messages about payments, deliveries, prizes or "suspicious activity" are checked by contacting the company yourself, never through the link or number in the message.',
  },
  {
    key: 'PS-02',
    title: 'Bank and card alerts are turned on',
    guidance: 'Notifications for payments and sign-ins help you spot fraud within minutes instead of weeks.',
  },
  {
    key: 'PS-03',
    title: 'Social media shares little that could answer security questions',
    guidance:
      'Profiles are private or limited, and posts avoid details like your birthday, address, pets’ names or when you’re away from home.',
  },

  // Home Wi-Fi
  {
    key: 'PH-01',
    title: 'The router’s admin password isn’t the one it came with',
    guidance: 'The password for the router settings (not the Wi-Fi password) is unique, and remote admin is off unless you need it.',
  },
  {
    key: 'PH-02',
    title: 'Wi-Fi uses WPA2 or WPA3 with a strong password',
    guidance: 'Guests and smart-home gadgets go on a guest network if your router has one.',
  },
  {
    key: 'PH-03',
    title: 'The router gets its updates',
    guidance: 'Automatic updates are on, or you check for them every few months. Very old routers that no longer get updates are replaced.',
  },

  // If something goes wrong
  {
    key: 'PR-01',
    title: 'You know what to do if an account is taken over',
    guidance:
      'You know where each important service’s recovery page is, have backup codes to hand, and have your bank’s fraud number saved.',
  },
  {
    key: 'PR-02',
    title: 'Someone you trust could get into essential accounts in an emergency',
    guidance:
      'Legacy or emergency contacts are set up (for example in your password manager, Apple or Google account), so family can reach what they need if something happens to you.',
  },
]

export interface Catalog {
  categories: ControlCategory[]
  controls: Control[]
}

export const CATALOGS: Record<WorkspaceProfile, Catalog> = {
  business: { categories: BUSINESS_CATEGORIES, controls: BUSINESS_CONTROLS },
  personal: { categories: PERSONAL_CATEGORIES, controls: PERSONAL_CONTROLS },
}

export function categoryForKey(key: string, catalog: Catalog): string {
  const prefix = key.split('-')[0]?.toUpperCase()
  return (
    catalog.categories.find((category) => category.prefix === prefix)?.name ??
    CUSTOM_CATEGORY
  )
}

const KEYS_BY_PROFILE = Object.fromEntries(
  Object.entries(CATALOGS).map(([profile, catalog]) => [
    profile,
    new Set(catalog.controls.map((control) => control.key)),
  ]),
) as Record<WorkspaceProfile, Set<string>>

/** A key from the other profile's checklist: kept in the database, but hidden. */
export function isOtherChecklistKey(key: string, profile: WorkspaceProfile): boolean {
  const upper = key.toUpperCase()
  return (Object.keys(KEYS_BY_PROFILE) as WorkspaceProfile[]).some(
    (other) => other !== profile && KEYS_BY_PROFILE[other].has(upper),
  )
}

/**
 * Answers that go out of date by themselves: people join, backups stop, updates
 * end. The check-up asks about these again after CHECK_UP_DAYS. Both are repeated
 * in backend/app/score.py for the reminder; tests/test_score.py checks.
 */
export const CHECK_UP_DAYS = 90
export const CHECK_UP_KEYS = [
  'AC-03', 'AC-04', 'DV-01', 'DV-02', 'DV-03', 'DP-01', 'DP-02', 'DP-03', 'NW-01', 'IR-01', 'VC-01', 'VC-02',
  'PA-04', 'PD-01', 'PD-02', 'PD-04', 'PB-01', 'PB-02', 'PB-03', 'PS-02', 'PH-03', 'PR-02',
]
