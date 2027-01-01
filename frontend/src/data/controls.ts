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
  { prefix: 'AC', name: 'Identity and access' },
  { prefix: 'DV', name: 'Devices and updates' },
  { prefix: 'DP', name: 'Data protection and backups' },
  { prefix: 'EM', name: 'Email and phishing resilience' },
  { prefix: 'NW', name: 'Network and remote access' },
  { prefix: 'IR', name: 'Incident preparation' },
  { prefix: 'VC', name: 'Vendor and cloud services' },
]

export const CUSTOM_CATEGORY = 'Custom controls'

export const BUSINESS_CONTROLS: Control[] = [
  // Identity and access
  {
    key: 'AC-01',
    title: 'Administrative accounts use MFA',
    guidance:
      'Admin accounts for email, cloud services, and devices require multi-factor authentication. Evidence: MFA settings screenshot or admin report.',
  },
  {
    key: 'AC-02',
    title: 'All staff accounts use MFA',
    guidance:
      'Every employee login to email and core business apps requires a second factor.',
  },
  {
    key: 'AC-03',
    title: 'Access is removed when staff leave',
    guidance:
      'A documented offboarding step disables accounts and recovers devices on or before the last day.',
  },
  {
    key: 'AC-04',
    title: 'Admin rights are limited to those who need them',
    guidance:
      'Staff use standard accounts day to day; a short, reviewed list of people hold admin access.',
  },

  // Devices and updates
  {
    key: 'DV-01',
    title: 'Operating systems update automatically',
    guidance:
      'Laptops, desktops, and phones install security updates automatically or within 14 days.',
  },
  {
    key: 'DV-02',
    title: 'Devices have disk encryption enabled',
    guidance:
      'BitLocker, FileVault, or the mobile equivalent is on for every device that holds business data.',
  },
  {
    key: 'DV-03',
    title: 'Devices run endpoint protection',
    guidance:
      'Built-in or third-party anti-malware is enabled and reporting on every computer.',
  },
  {
    key: 'DV-04',
    title: 'Unsupported devices are replaced',
    guidance:
      'No business device runs an operating system that no longer receives security updates.',
  },

  // Data protection and backups
  {
    key: 'DP-01',
    title: 'Critical data is backed up automatically',
    guidance:
      'Key business data and systems are backed up on a schedule without relying on someone to remember.',
  },
  {
    key: 'DP-02',
    title: 'A backup copy is kept offline or immutable',
    guidance:
      'At least one backup cannot be altered or deleted by ransomware on the main network.',
  },
  {
    key: 'DP-03',
    title: 'Backup restores are tested',
    guidance:
      'A restore has been tested in the last 12 months, and the result was recorded.',
  },

  // Email and phishing resilience
  {
    key: 'EM-01',
    title: 'Email filtering blocks spam and malware',
    guidance:
      'The email provider’s spam, phishing, and attachment protections are enabled.',
  },
  {
    key: 'EM-02',
    title: 'SPF, DKIM, and DMARC are configured',
    guidance:
      'The business domain publishes SPF, DKIM, and a DMARC policy to reduce spoofing.',
  },
  {
    key: 'EM-03',
    title: 'Staff receive phishing awareness training',
    guidance:
      'Employees are trained at least yearly to spot and report suspicious messages.',
  },

  // Network and remote access
  {
    key: 'NW-01',
    title: 'Router and firewall firmware is current',
    guidance:
      'Network equipment runs supported firmware, and default admin passwords have been changed.',
  },
  {
    key: 'NW-02',
    title: 'Guest Wi-Fi is separated from business systems',
    guidance:
      'Visitors and personal devices use a separate network from business computers and servers.',
  },
  {
    key: 'NW-03',
    title: 'Remote access requires MFA',
    guidance:
      'VPN, remote desktop, and remote management tools require multi-factor authentication.',
  },

  // Incident preparation
  {
    key: 'IR-01',
    title: 'Incident response contacts are documented',
    guidance:
      'Staff know who to call (IT provider, insurer, bank) if something goes wrong, and the list is current.',
  },
  {
    key: 'IR-02',
    title: 'A basic incident response plan exists',
    guidance:
      'A short written plan covers first steps for lost devices, account compromise, and ransomware.',
  },

  // Vendor and cloud services
  {
    key: 'VC-01',
    title: 'Critical vendors and cloud services are listed',
    guidance:
      'An up-to-date list shows which vendors and cloud apps hold business data and who owns each one.',
  },
  {
    key: 'VC-02',
    title: 'Vendor access is reviewed periodically',
    guidance:
      'Accounts and access held by IT providers and other vendors are reviewed at least yearly.',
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
    title: 'Your main email account uses two-step verification',
    guidance:
      'Signing in on a new device needs a code, an app prompt or a security key as well as your password. Do this first: your email can reset the passwords of almost everything else.',
  },
  {
    key: 'PA-02',
    title: 'Banking, payment and shopping accounts use two-step verification',
    guidance:
      'Turn it on for your bank, card, PayPal-style and big shopping accounts, and anywhere your card details are saved.',
  },
  {
    key: 'PA-03',
    title: 'Every important account has its own password, kept in a password manager',
    guidance:
      "No password is used on more than one account. A password manager (built into your phone or browser, or a separate app) remembers them so you don't have to.",
  },
  {
    key: 'PA-04',
    title: 'Account recovery details are up to date',
    guidance:
      "Your main accounts have a current recovery phone number and backup email, and any backup codes are saved somewhere safe that isn't the account itself.",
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
    guidance: "Find My (Apple) or Find My Device (Google, Microsoft) is turned on, and you know how to use it from someone else's device.",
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
      "An external drive kept unplugged, or a second service, holds a copy you'd still have if your main account were locked or your files were encrypted by ransomware.",
  },
  {
    key: 'PB-03',
    title: "You've tried getting a file back from your backup",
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
      'Profiles are private or limited, and posts avoid details like your birthday, address, pets\' names or when you\'re away from home.',
  },

  // Home Wi-Fi
  {
    key: 'PH-01',
    title: "The router's admin password has been changed from the default",
    guidance: 'The password for the router settings (not the Wi-Fi password) is unique, and remote admin is off unless you need it.',
  },
  {
    key: 'PH-02',
    title: 'Wi-Fi uses WPA2 or WPA3 with a strong password',
    guidance: 'Guests and smart-home gadgets go on a guest network if your router has one.',
  },
  {
    key: 'PH-03',
    title: "The router's software is up to date",
    guidance: 'Automatic updates are on, or you check for them every few months. Very old routers that no longer get updates are replaced.',
  },

  // If something goes wrong
  {
    key: 'PR-01',
    title: 'You know what to do if an account is taken over',
    guidance:
      "You know where each important service's recovery page is, have backup codes to hand, and have your bank's fraud number saved.",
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
