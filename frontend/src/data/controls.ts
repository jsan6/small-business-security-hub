// Baseline control questionnaire for small businesses, grouped by the
// categories in docs/PRODUCT-BRIEF.md. Assessments are matched to controls
// by control_key; keys not listed here appear under "Custom controls".

export interface ControlCategory {
  prefix: string
  name: string
}

export interface Control {
  key: string
  title: string
  guidance: string
}

export const CONTROL_CATEGORIES: ControlCategory[] = [
  { prefix: 'AC', name: 'Identity and access' },
  { prefix: 'DV', name: 'Devices and updates' },
  { prefix: 'DP', name: 'Data protection and backups' },
  { prefix: 'EM', name: 'Email and phishing resilience' },
  { prefix: 'NW', name: 'Network and remote access' },
  { prefix: 'IR', name: 'Incident preparation' },
  { prefix: 'VC', name: 'Vendor and cloud services' },
]

export const CUSTOM_CATEGORY = 'Custom controls'

export const CONTROLS: Control[] = [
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

export function categoryForKey(key: string): string {
  const prefix = key.split('-')[0]?.toUpperCase()
  return (
    CONTROL_CATEGORIES.find((category) => category.prefix === prefix)?.name ??
    CUSTOM_CATEGORY
  )
}
