// "Just bought something": five minutes of setup, by type of device. General
// steps on purpose: no links and no brand menus, so nothing here goes stale.

export interface SetupStep {
  /** The same step under "Protect it" on the Network page (backend/app/network_steps.py), so it's only done once. */
  key?: 'update' | 'password' | 'two_step' | 'guest'
  title: string
  how: string
}

export interface SetupGuide {
  label: string
  steps: SetupStep[]
}

const UPDATE = (where: string): SetupStep => ({
  key: 'update', title: 'Update it before you use it', how: `${where} It may have been in its box for a year. Turn on automatic updates too.`,
})
const ACCOUNT: SetupStep = {
  key: 'password', title: 'Give its account a password of its own',
  how: 'Does its app ask you to make an account? Use a password you don’t use anywhere else, and save it in your password manager.',
}
const GUEST: SetupStep = {
  key: 'guest', title: 'Put it on your guest network',
  how: 'If you have one, choose it while setting up. Then it can’t reach your computers and phones. Something that has to talk to your phone directly may need your main Wi-Fi.',
}
const REGISTER: SetupStep = {
  title: 'Keep the receipt and the model name',
  how: 'You need them for the warranty, and to hear about a recall or a security problem. “Add to my devices” has room for the model.',
}

export const SETUP_GUIDES: Record<string, SetupGuide> = {
  tv: {
    label: 'Smart TV or streaming box',
    steps: [
      UPDATE('In its settings, look for “Software update” or “System update”.'),
      { title: 'Say no to tracking what you watch', how: 'In the privacy settings, turn off anything like “viewing information”, “content recognition” or “personalized ads”. The TV works the same without it.' },
      { title: 'Turn off the microphone or camera you don’t use', how: 'Look under privacy or voice settings. Some have a switch or a cover.' },
      ACCOUNT, GUEST,
    ],
  },
  camera: {
    label: 'Camera or doorbell',
    steps: [
      UPDATE('In its app, look for “Firmware” or “Device update”.'),
      { ...ACCOUNT, how: 'Whoever can sign in can watch. Use a password you don’t use anywhere else. If the camera itself has one too, like “admin”, change that as well.' },
      { key: 'two_step', title: 'Turn on two-step sign-in', how: 'In its app, under your account or security. Then a stolen password alone isn’t enough to watch.' },
      { title: 'Choose what it sees, and who else does', how: 'Keep it off bedrooms and the neighbors. In the app, check who it’s shared with and how long recordings are kept.' },
      GUEST,
    ],
  },
  speaker: {
    label: 'Smart speaker',
    steps: [
      UPDATE('In its app, look for “Software version” or “Device update”. Most do it by themselves.'),
      ACCOUNT,
      { title: 'Decide what happens to recordings', how: 'In the app’s privacy settings, choose not to save voice recordings, or to delete them by themselves.' },
      { title: 'Turn off buying by voice, or add a PIN', how: 'Otherwise anyone in the room can order something, children and the TV included.' },
      { title: 'Find the microphone button', how: 'Press it once so you know how to switch the microphone off, and what the light looks like then.' },
    ],
  },
  router: {
    label: 'Router or Wi-Fi extender',
    steps: [
      { title: 'Change its admin password', how: 'That’s the one for its settings page, not the Wi-Fi password. Save it in your password manager.' },
      UPDATE('In its app or settings page, look for “Firmware” or “Router update”.'),
      { title: 'Choose WPA3 or WPA2, and a long Wi-Fi password', how: 'Four or more unrelated words are strong and easy to type on a TV.' },
      { title: 'Turn on a guest network', how: 'For visitors and smart devices, with a password of its own.' },
      { title: 'Turn off WPS and UPnP', how: 'Two shortcuts that are easy to misuse. The Network page explains both, with steps for your router.' },
    ],
  },
  phone: {
    label: 'Phone or tablet',
    steps: [
      UPDATE('In Settings, look for “Software Update” or “System update”.'),
      { title: 'Set a screen lock', how: 'Six digits or more, and your fingerprint or face if it has that.' },
      { title: 'Turn on “find my device”', how: 'So you can find, lock or erase it when it’s lost. Try it once from another device.' },
      { title: 'Turn on backups', how: 'To your account or your computer. Then a lost phone is only a lost phone.' },
      { title: 'Erase the old one before it leaves the house', how: 'First check that everything arrived on the new one. Then sign out of your account on the old one and choose “Erase” in its settings.' },
    ],
  },
  computer: {
    label: 'Computer',
    steps: [
      UPDATE('On a Mac: System Settings, General, Software Update. On Windows: Settings, Windows Update.'),
      { title: 'Turn on disk encryption', how: 'FileVault on a Mac, “Device encryption” or BitLocker on Windows. Then a thief can’t read your files. Save the recovery key somewhere else than on this computer.' },
      { title: 'Set up a backup', how: 'To an external drive or the cloud. Do it today: nobody does it later.' },
      { title: 'Remove what you didn’t ask for', how: 'Trial antivirus and extra toolbars. The protection that comes with Windows and macOS is a good start.' },
      { title: 'Add it to your Device checks page', how: 'The checker then looks at these settings every day, and tells you if one changes.' },
    ],
  },
  printer: {
    label: 'Printer',
    steps: [
      UPDATE('In its app or on its screen, look for “Firmware” or “Update”.'),
      { key: 'password', title: 'Change its settings password', how: 'Type its address (on its network page or screen) in a browser. The factory password is often the same for every one they made.' },
      { title: 'Turn off what you don’t use', how: 'Printing from the internet, faxing, and “Wi-Fi Direct” if your devices are on the same Wi-Fi anyway.' },
      { title: 'Put it on your normal Wi-Fi, not the guest one', how: 'On the guest network your computers usually can’t print on it.' },
      REGISTER,
    ],
  },
  console: {
    label: 'Game console',
    steps: [
      UPDATE('In its settings, look for “System update”.'),
      ACCOUNT,
      { title: 'Turn on two-step sign-in', how: 'Game accounts are stolen a lot, because of what’s been bought in them.' },
      { title: 'Ask for a password when buying', how: 'And remove the saved card if children play.' },
      { title: 'Set up the family settings', how: 'Who can send messages, which games, how long. Do it before the first evening.' },
    ],
  },
  plug: {
    label: 'Smart plug, light or something else for the home',
    steps: [
      UPDATE('In its app, look for “Firmware” or “Device update”.'),
      ACCOUNT,
      { title: 'Give the app as little as it needs', how: 'It usually needs Bluetooth or your network for the setup. It rarely needs your contacts, microphone or exact location afterwards.' },
      GUEST, REGISTER,
    ],
  },
}

/** The Network page's types (backend/app/network_types.py) that share a guide. Left out: nothing that fits. */
const FOR_KIND: Record<string, string> = {
  tv: 'tv', streaming: 'tv', camera: 'camera', doorbell: 'camera', speaker: 'speaker', router: 'router', extender: 'router',
  phone: 'phone', tablet: 'phone', computer: 'computer', printer: 'printer', console: 'console',
  plug: 'plug', light: 'plug', hub: 'plug', thermostat: 'plug', lock: 'plug', appliance: 'plug',
}
export const guideForKind = (kind: string): string | null => FOR_KIND[kind] ?? null

const WORDS: [RegExp, string][] = [
  [/camera|doorbell|webcam/i, 'camera'], [/\btv\b|television|roku|chromecast|streaming/i, 'tv'],
  [/speaker|echo\b|homepod/i, 'speaker'], [/router|extender|mesh|network equipment/i, 'router'],
  [/printer|scanner/i, 'printer'], [/playstation|xbox|nintendo|console/i, 'console'],
  [/phone|mobile|tablet|ipad|pixel\b|galaxy/i, 'phone'], [/laptop|desktop|macbook|imac|computer|\bpc\b/i, 'computer'],
  [/plug|bulb|\blight|thermostat|smart lock/i, 'plug'],
]
/** From what someone typed in the Asset Inventory form: its name says more than its type. */
export function guideForAsset(name: string, type: string): string | null {
  for (const text of [name, type]) {
    const found = WORDS.find(([words]) => words.test(text))
    if (found) return found[1]
  }
  return null
}

const DAYS = 30
/** Yours, and first seen lately: not one of those the first scans found, which you've had for a while. */
export function justBought(
  device: { kind: string; answer: string | null; starting: boolean; first_seen_at: string; unreadable: boolean; checklist: string[]; steps: string[] },
  now = Date.now(),
): boolean {
  const finished = device.checklist.length > 0 && device.checklist.every((step) => device.steps.includes(step))
  return device.answer === 'mine' && !device.starting && !device.unreadable && !finished && guideForKind(device.kind) !== null
    && now - new Date(device.first_seen_at).getTime() < DAYS * 86_400_000
}
