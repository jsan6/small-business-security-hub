// "Show me how" for each checklist item: short steps, and links to official
// pages only (the maker of the device or service, or a government cyber
// security agency). Menus move between versions, so the steps name the setting
// to look for, and the page says when they were last checked.
//
// Changing something here? Open the links again and update HOW_TO_CHECKED.
// tests/howTo.test.ts checks that every item has steps and every link is on
// OFFICIAL_SITES.

export const HOW_TO_CHECKED = 'December 2026'

export const OFFICIAL_SITES = [
  'support.apple.com', 'support.google.com', 'knowledge.workspace.google.com', 'support.microsoft.com', 'learn.microsoft.com',
  'www.ncsc.gov.uk', 'www.cisa.gov',
]

export interface HowTo {
  /** `on` is the device or service this step is for. Without it, the step is for everyone. */
  steps: { on?: string; text: string }[]
  links: { label: string; url: string }[]
}

const LINKS = {
  appleTwoStep: { label: 'Apple: two-factor authentication', url: 'https://support.apple.com/en-us/102660' },
  googleTwoStep: { label: 'Google: turn on 2-Step Verification', url: 'https://support.google.com/accounts/answer/185839' },
  microsoftTwoStep: { label: 'Microsoft: two-step verification', url: 'https://support.microsoft.com/en-us/accounts-billing/security/how-to-use-two-step-verification-with-your-microsoft-account' },
  ncscTwoStep: { label: 'NCSC: setting up 2-step verification', url: 'https://www.ncsc.gov.uk/guidance/setting-2-step-verification-2sv' },
  googleWorkspaceTwoStep: { label: 'Google Workspace: deploy 2-Step Verification', url: 'https://knowledge.workspace.google.com/admin/security/deploy-2-step-verification' },
  microsoft365TwoStep: { label: 'Microsoft 365: set up multifactor authentication', url: 'https://learn.microsoft.com/en-us/microsoft-365/security/set-up-multi-factor-authentication' },
  iphoneUpdate: { label: 'Apple: update your iPhone or iPad', url: 'https://support.apple.com/en-us/118575' },
  macUpdate: { label: 'Apple: update macOS', url: 'https://support.apple.com/en-us/108382' },
  androidUpdate: { label: 'Google: update Android', url: 'https://support.google.com/android/answer/7680439' },
  windowsUpdate: { label: 'Microsoft: install Windows updates', url: 'https://support.microsoft.com/en-us/windows/deployment/updates-lifecycle/install-windows-updates' },
  windows10: { label: 'Microsoft: Windows 10 support has ended', url: 'https://support.microsoft.com/en-us/windows/deployment/updates-lifecycle/windows-10-support-has-ended-on-october-14-2025' },
  fileVault: { label: 'Apple: FileVault', url: 'https://support.apple.com/guide/mac-help/protect-data-on-your-mac-with-filevault-mh11785/mac' },
  deviceEncryption: { label: 'Microsoft: Device Encryption', url: 'https://support.microsoft.com/en-us/windows/security/encryption/device-encryption-in-windows' },
  bitLockerKey: { label: 'Microsoft: find your BitLocker recovery key', url: 'https://support.microsoft.com/en-us/windows/security/encryption/find-your-bitlocker-recovery-key' },
  timeMachine: { label: 'Apple: back up your Mac with Time Machine', url: 'https://support.apple.com/en-us/104984' },
  timeMachineRestore: { label: 'Apple: restore files from Time Machine', url: 'https://support.apple.com/guide/mac-help/restore-files-mh11422/mac' },
  windowsBackup: { label: 'Microsoft: Windows Backup', url: 'https://support.microsoft.com/en-us/windows/experience/backup-recovery/back-up-and-restore-with-windows-backup' },
  offlineBackup: { label: 'NCSC: offline backups', url: 'https://www.ncsc.gov.uk/blog-post/offline-backups-in-an-online-world' },
  phishing: { label: 'NCSC: spot and report scams', url: 'https://www.ncsc.gov.uk/collection/phishing-scams' },
  routerSettings: { label: 'Apple: recommended router settings', url: 'https://support.apple.com/en-us/102766' },
  homeNetwork: { label: 'CISA: home network security', url: 'https://www.cisa.gov/news-events/news/home-network-security' },
  wireless: { label: 'CISA: securing wireless networks', url: 'https://www.cisa.gov/news-events/news/securing-wireless-networks' },
  hackedAccount: { label: 'NCSC: recovering a hacked account', url: 'https://www.ncsc.gov.uk/guidance/recovering-a-hacked-account' },
  smallBusiness: { label: 'NCSC: small organisations guide', url: 'https://www.ncsc.gov.uk/collection/small-organisations-guide-to-cyber-security' },
  irpBasics: { label: 'CISA: incident response plan basics', url: 'https://www.cisa.gov/resources-tools/resources/incident-response-plan-irp-basics' },
  ransomware: { label: 'CISA: #StopRansomware guide', url: 'https://www.cisa.gov/stopransomware/ransomware-guide' },
  supplyChain: { label: 'NCSC: supply chain security', url: 'https://www.ncsc.gov.uk/collection/supply-chain-security' },
}

export const HOW_TO: Record<string, HowTo> = {
  // ----------------------------------------- One person or a household
  'PA-01': {
    steps: [
      { on: 'Gmail', text: 'Open your Google Account, then Security & sign-in. Choose Turn on 2-Step Verification.' },
      { on: 'iCloud Mail', text: 'On your iPhone, open Settings, tap your name, then Sign-In & Security. Two-factor authentication should say On.' },
      { on: 'Outlook or Hotmail', text: 'Sign in at account.microsoft.com/security, choose Manage how I sign in, and turn on two-step verification.' },
      { text: 'Another provider? Look for “security” or “two-factor” in its account settings.' },
      { text: 'Save the backup codes it gives you somewhere other than that email account.' },
    ],
    links: [LINKS.googleTwoStep, LINKS.appleTwoStep, LINKS.microsoftTwoStep],
  },
  'PA-02': {
    steps: [
      { text: 'List the accounts that hold money or your card: bank, cards, PayPal, Amazon and similar.' },
      { text: 'In each one’s app or website, look for Security, then “two-step”, “2FA” or “two-factor”.' },
      { text: 'If you can choose, pick an authenticator app or a passkey rather than text messages. A text is still much better than nothing.' },
      { text: 'Go to each site yourself. Never follow a link in a message that asks you to “turn on security”.' },
    ],
    links: [LINKS.ncscTwoStep],
  },
  'PA-03': {
    steps: [
      { on: 'iPhone, iPad or Mac', text: 'Open the Passwords app. Its Security section lists passwords that are reused, weak or leaked.' },
      { on: 'Chrome or Android', text: 'Open Google Password Manager (in Chrome’s settings, under Passwords) and run Checkup.' },
      { text: 'Start with your email, bank and phone company. Change each reused password to a new one that the password manager makes up.' },
      { text: 'Do a few at a time, whenever you next sign in somewhere.' },
    ],
    links: [
      { label: 'Apple: find saved passwords', url: 'https://support.apple.com/en-us/104955' },
      { label: 'Google: manage passwords in Chrome', url: 'https://support.google.com/chrome/answer/95606' },
    ],
  },
  'PA-04': {
    steps: [
      { on: 'Google', text: 'Open your Google Account, then Security & sign-in. Check the recovery phone and recovery email.' },
      { on: 'Apple', text: 'Open Settings, tap your name, then Sign-In & Security. Check the trusted phone numbers.' },
      { on: 'Microsoft', text: 'Sign in at account.microsoft.com/security and check the ways to prove who you are.' },
      { text: 'Remove old phone numbers and addresses you no longer use.' },
      { text: 'Print your backup codes, or keep them in your password manager.' },
    ],
    links: [
      { label: 'Google: set up recovery options', url: 'https://support.google.com/accounts/answer/183723' },
      { label: 'Google: backup codes', url: 'https://support.google.com/accounts/answer/1187538' },
      LINKS.appleTwoStep,
    ],
  },
  'PD-01': {
    steps: [
      { on: 'iPhone or iPad', text: 'Settings › General › Software Update › Automatic Updates. Turn on Automatically Install.' },
      { on: 'Mac', text: 'System Settings › General › Software Update. Open the details next to Automatic Updates and turn them all on.' },
      { on: 'Android', text: 'Settings › System › Software updates. Names differ a little between makers.' },
      { on: 'Windows', text: 'Start › Settings › Windows Update › Check for updates. Support for Windows 10 has ended, so plan to move to Windows 11.' },
    ],
    links: [LINKS.iphoneUpdate, LINKS.macUpdate, LINKS.androidUpdate, LINKS.windowsUpdate],
  },
  'PD-02': {
    steps: [
      { on: 'iPhone or iPad', text: 'Settings › Face ID & Passcode (or Touch ID & Passcode) › Turn Passcode On. Then Settings › Display & Brightness › Auto-Lock.' },
      { on: 'Android', text: 'Settings › Security › Screen lock. Choose a PIN, password or fingerprint.' },
      { on: 'Mac', text: 'System Settings › Lock Screen. Require a password soon after the screen turns off.' },
      { on: 'Windows', text: 'Start › Settings › Accounts › Sign-in options. Set up a PIN, fingerprint or face.' },
    ],
    links: [
      { label: 'Apple: use a passcode', url: 'https://support.apple.com/en-us/119586' },
      { label: 'Google: set a screen lock', url: 'https://support.google.com/android/answer/9079129' },
    ],
  },
  'PD-03': {
    steps: [
      { on: 'iPhone, iPad or Android', text: 'Set a screen lock. That turns encryption on for iPhones, iPads and almost every Android phone in use today.' },
      { on: 'Mac', text: 'System Settings › Privacy & Security › FileVault. Turn it on.' },
      { on: 'Windows', text: 'Search Settings for “device encryption” and turn it on. If it isn’t there, search for “BitLocker”.' },
      { text: 'Save the recovery key in your password manager or on paper. Without it, a problem with the computer can lock you out for good.' },
    ],
    links: [LINKS.fileVault, LINKS.deviceEncryption, LINKS.bitLockerKey],
  },
  'PD-04': {
    steps: [
      { on: 'iPhone or iPad', text: 'Settings › your name › Find My. Turn on Find My iPhone or iPad.' },
      { on: 'Mac', text: 'System Settings › your name › iCloud. Turn on Find My Mac.' },
      { on: 'Android', text: 'Settings › Google › All services › Find Hub (it used to be called Find My Device).' },
      { on: 'Windows', text: 'Search Settings for “Find my device” and turn it on.' },
      { text: 'Practise once: sign in at icloud.com/find, google.com/android/find or account.microsoft.com/devices from another device and find yours on the map.' },
    ],
    links: [
      { label: 'Apple: turn on Find My', url: 'https://support.apple.com/en-us/102648' },
      { label: 'Google: be ready to find a lost Android', url: 'https://support.google.com/android/answer/3265955' },
      { label: 'Microsoft: find a lost Windows device', url: 'https://support.microsoft.com/en-us/accounts-billing/security/find-and-lock-a-lost-windows-device' },
    ],
  },
  'PB-01': {
    steps: [
      { on: 'iPhone or iPad', text: 'Settings › your name › iCloud › iCloud Backup. For photos, turn on Photos in the same place.' },
      { on: 'Android', text: 'Settings › Google › All services › Backup. For photos, turn on backup in Google Photos.' },
      { on: 'Mac', text: 'Plug in an external drive, then System Settings › General › Time Machine › Add Backup Disk.' },
      { on: 'Windows', text: 'Open Windows Backup from the Start menu and choose what to back up.' },
    ],
    links: [
      { label: 'Apple: back up your iPhone or iPad', url: 'https://support.apple.com/en-us/118426' },
      { label: 'Google: back up your Android', url: 'https://support.google.com/android/answer/2819582' },
      LINKS.timeMachine,
      LINKS.windowsBackup,
    ],
  },
  'PB-02': {
    steps: [
      { text: 'Pick what you couldn’t bear to lose: photos, tax papers, anything you wrote.' },
      { text: 'Copy it to an external drive, then unplug the drive and put it somewhere safe.' },
      { text: 'Set a reminder to do it again every few months.' },
      { text: 'A second cloud service also counts, if it has its own password.' },
    ],
    links: [LINKS.offlineBackup],
  },
  'PB-03': {
    steps: [
      { text: 'Pick one photo or document that’s in your backup.' },
      { on: 'Mac', text: 'Open the folder it was in, then open Time Machine and go back to an earlier day.' },
      { on: 'iCloud or Google Photos', text: 'Sign in on a different device and download the file there.' },
      { on: 'External drive', text: 'Plug it in and open the file from the drive.' },
      { text: 'Open the file you got back, to be sure it isn’t empty or damaged.' },
    ],
    links: [LINKS.timeMachineRestore, { label: 'Google: download your photos', url: 'https://support.google.com/photos/answer/7652919' }],
  },
  'PS-01': {
    steps: [
      { text: 'Agree on one rule at home: nobody pays, or shares a code, because of a call or message. Hang up and check first.' },
      { text: 'Check with the number on your bank card or the company’s own app, never the one in the message.' },
      { text: 'If “a relative” needs money urgently, call them on the number you already have.' },
      { text: 'Nobody honest asks for a sign-in code, a gift card or remote control of your computer.' },
    ],
    links: [LINKS.phishing],
  },
  'PS-02': {
    steps: [
      { text: 'Open your bank’s app and look for Alerts or Notifications.' },
      { text: 'Turn on alerts for every payment, or for the smallest amount it allows.' },
      { text: 'Turn on alerts for sign-ins and changed details too.' },
      { text: 'Do the same for each card and payment app.' },
    ],
    links: [LINKS.phishing],
  },
  'PS-03': {
    steps: [
      { text: 'Open your profile while signed out, or ask a friend, to see what strangers see.' },
      { text: 'In the app’s privacy settings, limit your posts and friends list to people you know.' },
      { text: 'Remove your birthday, address, phone number and school.' },
      { text: 'Post holiday photos after you’re home.' },
    ],
    links: [{ label: 'NCSC: using social media safely', url: 'https://www.ncsc.gov.uk/guidance/social-media-how-to-use-it-safely' }],
  },
  'PH-01': {
    steps: [
      { text: 'Find the router’s app, or the address and admin password printed on its label.' },
      { text: 'Sign in and look for “admin password” or “router password”. This isn’t the Wi-Fi password.' },
      { text: 'Change it to a new one, and save it in your password manager.' },
      { text: 'Turn off remote management, unless you know you need it.' },
      { text: 'If your internet company supplied the router, it can help.' },
    ],
    links: [LINKS.homeNetwork],
  },
  'PH-02': {
    steps: [
      { text: 'Open the router’s app or settings page, then its Wi-Fi or wireless settings.' },
      { text: 'Set security to WPA3, or “WPA2/WPA3” if older devices need it. Never WEP or Open.' },
      { text: 'Use a long Wi-Fi password: four random words work well.' },
      { text: 'Turn on the guest network for visitors and smart-home gadgets.' },
    ],
    links: [LINKS.routerSettings, LINKS.wireless],
  },
  'PH-03': {
    steps: [
      { text: 'Open the router’s app or settings page and look for “firmware” or “software update”.' },
      { text: 'Install what’s offered, and turn on automatic updates if it has them.' },
      { text: 'Look up the model on its maker’s website. If it no longer gets updates, replace it.' },
      { text: 'Ask your internet company: many replace old routers free.' },
    ],
    links: [LINKS.homeNetwork, LINKS.routerSettings],
  },
  'PR-01': {
    steps: [
      { text: 'Save your bank’s fraud number in your phone, and on paper. It’s on the back of your card.' },
      { text: 'Save the recovery pages below for the accounts you use.' },
      { text: 'Know the order: get the email account back first, then change the passwords of everything that uses it.' },
    ],
    links: [
      { label: 'Google: secure a hacked account', url: 'https://support.google.com/accounts/answer/6294825' },
      { label: 'Apple: if your account was compromised', url: 'https://support.apple.com/en-us/102560' },
      { label: 'Microsoft: recover a hacked account', url: 'https://support.microsoft.com/en-us/accounts-billing/manage/how-to-recover-a-hacked-or-compromised-microsoft-account' },
      LINKS.hackedAccount,
    ],
  },
  'PR-02': {
    steps: [
      { on: 'Apple', text: 'Settings › your name › Sign-In & Security › Legacy Contact › Add Legacy Contact.' },
      { on: 'Google', text: 'Set up Inactive Account Manager. It shares what you choose with someone after a time you choose.' },
      { on: 'Password manager', text: 'Look for “emergency access” in its settings.' },
      { text: 'Tell the person that you did it, and where any printed codes are.' },
    ],
    links: [
      { label: 'Apple: add a Legacy Contact', url: 'https://support.apple.com/en-us/102631' },
      { label: 'Google: Inactive Account Manager', url: 'https://support.google.com/accounts/answer/3036546' },
    ],
  },

  // ----------------------------------------- A business or team
  'AC-01': {
    steps: [
      { text: 'List every admin account: email, website, bank, accounting, cloud storage, router.' },
      { on: 'Google Workspace', text: 'In the Admin console, open Security › 2-Step Verification and enforce it, admins first.' },
      { on: 'Microsoft 365', text: 'Turn on security defaults, which ask everyone for multifactor authentication.' },
      { text: 'Use an authenticator app, passkey or security key for admins, not text messages.' },
      { text: 'Keep a second admin account with its own second step, so one lost phone doesn’t lock you out.' },
    ],
    links: [LINKS.googleWorkspaceTwoStep, LINKS.microsoft365TwoStep],
  },
  'AC-02': {
    steps: [
      { text: 'Tell people a week before, and help them set it up on their phones.' },
      { on: 'Google Workspace', text: 'Allow 2-Step Verification, then enforce it from a date. The admin reports show who hasn’t enrolled.' },
      { on: 'Microsoft 365', text: 'Turn on security defaults for everyone.' },
      { text: 'Then do the other main apps, starting with those that hold money or customer data.' },
    ],
    links: [
      LINKS.googleWorkspaceTwoStep,
      LINKS.microsoft365TwoStep,
      { label: 'CISA: require multifactor authentication', url: 'https://www.cisa.gov/audiences/small-and-medium-businesses/secure-your-business/require-multifactor-authentication' },
    ],
  },
  'AC-03': {
    steps: [
      { text: 'Write a one-page leaver list: email, apps, shared passwords, building keys, devices to return.' },
      { text: 'Name who does it, and do it on the last day. For a difficult departure, do it before the conversation ends.' },
      { text: 'Block sign-in and sign the person out everywhere first. Delete the account later, once files and email have been handed over.' },
      { text: 'Change any shared password the person knew.' },
    ],
    links: [
      { label: 'Microsoft 365: remove a former employee', url: 'https://learn.microsoft.com/en-us/microsoft-365/identity/remove-former-employee' },
      { label: 'Google Workspace: after an employee leaves', url: 'https://knowledge.workspace.google.com/admin/users/maintain-data-security-after-an-employee-leaves' },
    ],
  },
  'AC-04': {
    steps: [
      { text: 'List who is an admin in each main system, and on their own computer.' },
      { text: 'Remove admin rights from anyone who doesn’t need them weekly.' },
      { text: 'Give people who do need them two accounts: a normal one for every day, and an admin one.' },
      { text: 'Look at the list again every 6 months.' },
    ],
    links: [
      { label: 'Microsoft 365: about admin roles', url: 'https://learn.microsoft.com/en-us/microsoft-365/admin-center/about-admin-roles' },
      { label: 'Google Workspace: administrator roles', url: 'https://knowledge.workspace.google.com/admin/users/prebuilt-administrator-roles' },
    ],
  },
  'DV-01': {
    steps: [
      { on: 'Windows', text: 'Start › Settings › Windows Update. Check for updates, and restart when it asks.' },
      { on: 'Mac', text: 'System Settings › General › Software Update. Turn on all the automatic updates.' },
      { on: 'Phones', text: 'Turn on automatic updates in the Software Update settings.' },
      { text: 'Add each computer on the Device checks page here, and its daily check will tell you about updates.' },
    ],
    links: [LINKS.windowsUpdate, LINKS.macUpdate, LINKS.iphoneUpdate, LINKS.androidUpdate],
  },
  'DV-02': {
    steps: [
      { on: 'Windows', text: 'Search Settings for “device encryption”. On Windows Pro, use BitLocker.' },
      { on: 'Mac', text: 'System Settings › Privacy & Security › FileVault. Turn it on.' },
      { on: 'Phones', text: 'Require a screen lock.' },
      { text: 'Keep every recovery key in the business’s password manager, not only with the person who uses the computer.' },
    ],
    links: [LINKS.deviceEncryption, LINKS.bitLockerKey, LINKS.fileVault],
  },
  'DV-03': {
    steps: [
      { on: 'Windows', text: 'Open Windows Security. Virus & threat protection should say no action is needed.' },
      { on: 'Mac', text: 'macOS has its own malware protection. Keep it working by installing updates.' },
      { text: 'If you pay for another product, check its console: every computer should be listed and reporting.' },
      { text: 'Remove expired trials. They can turn the built-in protection off.' },
    ],
    links: [
      { label: 'Microsoft: the Windows Security app', url: 'https://support.microsoft.com/en-us/windows/security/windows-security/stay-protected-with-the-windows-security-app' },
      { label: 'NCSC: securing your devices', url: 'https://www.ncsc.gov.uk/guidance/securing-your-devices' },
    ],
  },
  'DV-04': {
    steps: [
      { text: 'List each computer and phone with its system version. The Device checks page here shows it for the computers you added.' },
      { on: 'Windows', text: 'Support for Windows 10 ended in October 2025. Move to Windows 11, or replace the computer.' },
      { on: 'Mac, iPhone and iPad', text: 'If Software Update no longer offers the current version, check whether Apple still releases updates for the version it has.' },
      { text: 'Until it’s replaced, keep an old device off email, banking and customer data.' },
    ],
    links: [LINKS.windows10, { label: 'Apple: security releases', url: 'https://support.apple.com/en-us/100100' }],
  },
  'DP-01': {
    steps: [
      { text: 'List what the business can’t run without: accounts, customer records, orders, shared files.' },
      { text: 'For each, find out what backs it up. Files that sync aren’t a backup: deleting one copy deletes them all.' },
      { on: 'Mac', text: 'System Settings › General › Time Machine, with an external drive.' },
      { on: 'Windows', text: 'Use a backup product that keeps older versions of files. Windows Backup covers settings and your main folders.' },
      { text: 'Ask each cloud app what it keeps, and for how long.' },
    ],
    links: [LINKS.timeMachine, LINKS.windowsBackup, LINKS.smallBusiness],
  },
  'DP-02': {
    steps: [
      { text: 'Simplest: two external drives. Back up to one while the other is unplugged, and swap them every week.' },
      { text: 'Or use a cloud backup with “immutable” or “object lock” copies, which nobody can change for a set time.' },
      { text: 'Use a different password and admin account for backups than for everything else.' },
    ],
    links: [LINKS.offlineBackup, LINKS.ransomware],
  },
  'DP-03': {
    steps: [
      { text: 'Pick one important file and one whole system, such as the accounts.' },
      { text: 'Restore them somewhere separate, never over the live copy.' },
      { text: 'Open them and check that they’re complete and recent.' },
      { text: 'Write down the date, what you restored and how long it took. That’s your proof.' },
    ],
    links: [LINKS.timeMachineRestore, LINKS.ransomware],
  },
  'EM-01': {
    steps: [
      { on: 'Google Workspace', text: 'Admin console › Apps › Google Workspace › Gmail › Safety. Turn on the attachment, link and spoofing protections.' },
      { on: 'Microsoft 365', text: 'In the Defender portal, turn on the Standard preset security policy for everyone.' },
      { text: 'Look through the rules now and then: remove any that let a whole domain skip the filters.' },
    ],
    links: [
      { label: 'Google Workspace: phishing and malware protection', url: 'https://knowledge.workspace.google.com/admin/gmail/advanced/advanced-phishing-and-malware-protection' },
      { label: 'Microsoft 365: preset security policies', url: 'https://learn.microsoft.com/en-us/defender-office-365/preset-security-policies' },
    ],
  },
  'EM-02': {
    steps: [
      { text: 'Run the Domain check page here. It shows which of the three are missing.' },
      { text: 'List everything that sends email as you: your mail provider, newsletters, invoices, the website.' },
      { text: 'Add the SPF and DKIM records each one gives you, wherever your domain’s DNS is managed.' },
      { text: 'Add DMARC with p=none first. Read its reports for a few weeks, then move to quarantine and then reject.' },
    ],
    links: [
      { label: 'Google Workspace: set up SPF', url: 'https://knowledge.workspace.google.com/admin/security/set-up-spf' },
      { label: 'Google Workspace: set up DKIM', url: 'https://knowledge.workspace.google.com/admin/security/set-up-dkim' },
      { label: 'Google Workspace: set up DMARC', url: 'https://knowledge.workspace.google.com/admin/security/set-up-dmarc' },
      { label: 'Microsoft 365: email authentication', url: 'https://learn.microsoft.com/en-us/defender-office-365/email-authentication-about' },
    ],
  },
  'EM-03': {
    steps: [
      { text: 'Spend 20 minutes together on real examples, including a fake invoice and a “boss” asking for gift cards.' },
      { text: 'Agree on one way to report a suspicious message, and thank people who do, even when it’s nothing.' },
      { text: 'Agree that new bank details are always checked by phone, on a number you already had.' },
      { text: 'Repeat every year, and with each new starter. Write down the date.' },
    ],
    links: [
      { label: 'CISA: teach employees to avoid phishing', url: 'https://www.cisa.gov/audiences/small-and-medium-businesses/secure-your-business/teach-employees-avoid-phishing' },
      { label: 'NCSC: free training for staff', url: 'https://www.ncsc.gov.uk/training/v4/Top%20tips/Web%20package/content/index.html' },
      { label: 'NCSC: defending against phishing', url: 'https://www.ncsc.gov.uk/guidance/phishing' },
    ],
  },
  'NW-01': {
    steps: [
      { text: 'List the router, firewall, switches and Wi-Fi points, with their models.' },
      { text: 'Sign in to each one, install the latest firmware, and turn on automatic updates if it has them.' },
      { text: 'Change any default admin password, and turn off management from the internet.' },
      { text: 'Look up each model’s end-of-support date on its maker’s website.' },
    ],
    links: [LINKS.homeNetwork, LINKS.smallBusiness],
  },
  'NW-02': {
    steps: [
      { text: 'Turn on the guest network in the router or Wi-Fi settings, with its own password.' },
      { text: 'Check that “guests can’t reach the local network” (or “client isolation”) is on.' },
      { text: 'Put personal phones, TVs and cameras on it too.' },
      { text: 'Test it: join the guest network and try to open a shared folder or printer. It should fail.' },
    ],
    links: [LINKS.wireless, LINKS.routerSettings],
  },
  'NW-03': {
    steps: [
      { text: 'List every way in from outside: VPN, remote desktop, and tools such as TeamViewer or AnyDesk.' },
      { text: 'Turn off the ones nobody uses.' },
      { text: 'Turn on multifactor authentication for the rest. If one can’t do it, put it behind a VPN that can.' },
      { text: 'Never open Remote Desktop straight to the internet.' },
      { text: 'Include your IT provider’s access.' },
    ],
    links: [
      { label: 'CISA: require multifactor authentication', url: 'https://www.cisa.gov/audiences/small-and-medium-businesses/secure-your-business/require-multifactor-authentication' },
      LINKS.ransomware,
    ],
  },
  'IR-01': {
    steps: [
      { text: 'Write one page: IT provider, bank’s fraud line, insurer, internet company, key suppliers, and who decides.' },
      { text: 'Add out-of-hours numbers and your account or policy numbers.' },
      { text: 'Print it. In a bad week, the computers may be off.' },
      { text: 'Check the numbers every 6 months.' },
    ],
    links: [LINKS.irpBasics],
  },
  'IR-02': {
    steps: [
      { text: 'Write half a page for each: a lost device, a hacked email account, and ransomware.' },
      { text: 'For each: what to do in the first 10 minutes, who to call, and what not to do.' },
      { text: 'For ransomware, start with “unplug it from the network, but don’t turn it off”.' },
      { text: 'Talk one of them through with the team for 15 minutes, then fix what was unclear.' },
    ],
    links: [LINKS.irpBasics, LINKS.ransomware, { label: 'NCSC: incident management', url: 'https://www.ncsc.gov.uk/collection/incident-management' }],
  },
  'VC-01': {
    steps: [
      { text: 'Go through a year of card and bank statements for subscriptions. That finds most of them.' },
      { text: 'For each, write down what data it holds, who owns it here, and how you’d leave.' },
      { text: 'Mark the ones you couldn’t work a day without.' },
      { text: 'You can keep the list under Things you own here.' },
    ],
    links: [LINKS.supplyChain, LINKS.smallBusiness],
  },
  'VC-02': {
    steps: [
      { text: 'List the outside people who can sign in: IT provider, accountant, web developer.' },
      { text: 'Give each one their own account with multifactor authentication, never a shared password.' },
      { text: 'Remove access for finished projects.' },
      { text: 'Put a yearly review in your calendar, and note the date here.' },
    ],
    links: [LINKS.supplyChain],
  },
}
