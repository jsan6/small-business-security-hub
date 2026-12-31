// "Protect it": the words for each step. Which steps a type of device gets is
// the server's list (CHECKLISTS in backend/app/network_steps.py).

/** The part of a NetworkDevice (services/network.ts) that decides what's next. */
interface Mine {
  kind: string
  answer: string | null
  unreadable: boolean
  steps: string[]
  checklist: string[]
  computer: object | null
  phone: object | null
  maybe: { place: string } | null
}

export interface StepWords {
  title: string
  why: string
  how: string[]
}

const UPDATE: StepWords = {
  title: 'Update it',
  why: 'Updates close holes that people already know about.',
  how: [
    'Open its app, or its own settings, and look for “Update”, “Software” or “Firmware”.',
    'Install what’s there, and turn on automatic updates if it offers them.',
    'No updates for years? Then its maker has probably stopped. Plan to replace it.',
  ],
}

const ACCOUNT: StepWords = {
  title: 'Give its account a password of its own',
  why: 'Whoever can sign in to the account can use the device, from anywhere. Passwords stolen from one site are tried on all the others.',
  how: [
    'Open its app and find your account or profile.',
    'Choose a password you don’t use anywhere else, and save it in your password manager.',
    'Does the device itself have a password too, like “admin”? Change that as well.',
  ],
}

const ADMIN: StepWords = {
  title: 'Change its settings password',
  why: 'The one from the factory is often the same for every one they made, and easy to look up.',
  how: [
    'Open its settings page: type its address on your network (under Details) in a browser, or use the maker’s app.',
    'Look for “Administration”, “Security” or “Password”.',
    'Choose a new password and save it in your password manager.',
  ],
}

const TWO_STEP: StepWords = {
  title: 'Turn on two-step sign-in for its account',
  why: 'Then a stolen password alone isn’t enough to get in.',
  how: [
    'In its app, open your account and look for “Two-step verification” or “Two-factor authentication”.',
    'Follow the steps there. Is there no such setting? Mark this as done once you’ve looked.',
    'While you’re there, look at who it’s shared with, and remove anyone who shouldn’t have it.',
  ],
}

const GUEST: StepWords = {
  title: 'Move it to your guest network',
  why: 'If someone ever gets into it, they still can’t reach your computers and phones.',
  how: [
    'Turn on the guest network in your router’s app or settings page, if it has one.',
    'In the device’s Wi-Fi settings, choose the guest network’s name.',
    'Try it out. Something that has to talk to your phone directly can stop working there. Then put it back, and mark this as done: you’ve looked at it.',
  ],
}

const STEPS: Record<string, StepWords> = { update: UPDATE, password: ACCOUNT, two_step: TWO_STEP, guest: GUEST }

/** Different words for some types of device. */
const FOR_KIND: Record<string, Record<string, StepWords>> = {
  printer: { password: ADMIN },
  extender: { password: ADMIN },
  storage: {
    password: {
      ...ADMIN,
      why: 'Your files are on it. The password from the factory is often the same for every one they made.',
      how: [...ADMIN.how, 'Don’t need your files when you’re away from home? Turn off “remote access”.'],
    },
  },
  camera: { password: { ...ACCOUNT, why: 'Whoever can sign in to the account can watch, from anywhere. Passwords stolen from one site are tried on all the others.' } },
  doorbell: { password: { ...ACCOUNT, why: 'Whoever can sign in to the account can watch, from anywhere. Passwords stolen from one site are tried on all the others.' } },
  lock: { password: { ...ACCOUNT, why: 'Whoever can sign in to the account can open the door, from anywhere. Passwords stolen from one site are tried on all the others.' } },
}

export const stepWords = (kind: string, step: string): StepWords | undefined => FOR_KIND[kind]?.[step] ?? STEPS[step]

export type Next = 'checker' | 'phone' | 'checklist'

/** The one next step for a device that's yours. Null: nothing to offer. */
export function nextFor(device: Mine): Next | null {
  if (device.answer !== 'mine' || device.unreadable) return null
  if (device.checklist.length) return 'checklist'
  // "It's the same one" comes first, if there's one with the same name.
  if (device.kind === 'computer') return device.computer || device.maybe?.place === 'computer' ? null : 'checker'
  if (device.kind === 'phone' || device.kind === 'tablet') return device.phone || device.maybe?.place === 'phone' ? null : 'phone'
  return null
}

export const stepsDone = (device: Mine) => device.checklist.filter((step) => device.steps.includes(step)).length
