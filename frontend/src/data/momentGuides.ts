// Guides for a moment in life: a new phone, a new home. General steps on purpose, like
// setupGuides.ts: no links and few brand menus, so little here goes stale. The Apple and
// Android places were checked on January 2, 2027.
// The same step keys are in backend/app/guides.py; tests/guides.test.ts compares them.

export interface MomentStep { key: string; title: string; how: string }
export interface MomentGuide { key: 'new_phone' | 'we_moved'; title: string; about: string; finished: string; steps: MomentStep[] }

export const MOMENTS: MomentGuide[] = [
  {
    key: 'new_phone',
    title: 'New phone',
    about: 'Move to it without locking yourself out, and give the old one away empty. Do the steps in this order.',
    finished: 'All done. The new one is set up, and the old one is empty.',
    steps: [
      { key: 'backup', title: 'Back up the old phone', how: 'Search its settings for “backup”, start one, and wait until it says that it’s done.' },
      { key: 'copy', title: 'Copy everything to the new one', how: 'Turn the new phone on next to the old one and follow its steps. It can take an hour, so plug both in.' },
      { key: 'codes', title: 'Move your sign-in codes', how: 'Do you use an app that shows 6-digit codes? Open it on the new phone. Are the codes missing? Move them from the old phone with the app’s own “transfer” or “export”. Do this before you erase anything.' },
      { key: 'lock', title: 'Give it a screen lock', how: 'A PIN of 6 digits or more, then your fingerprint or face.' },
      { key: 'update', title: 'Install its updates', how: 'Look in Settings for “Software Update” or “System update”. Turn on automatic updates too.' },
      { key: 'find', title: 'Turn on finding it when it’s lost', how: 'iPhone: Settings, your name, Find My. Android: search the settings for “find my device”.' },
      { key: 'number', title: 'Check that calls and texts arrive', how: 'Ask someone to call and text you. Codes from your bank come here now.' },
      { key: 'accounts', title: 'Take the old phone out of your accounts', how: 'Your Apple or Google account has a list of your devices. Your bank’s app often has one too.' },
      { key: 'erase', title: 'Erase the old phone, last of all', how: 'Wait a week, in case something is missing. Then iPhone: Settings, General, Transfer or Reset iPhone. Android: search the settings for “reset”. Take out the SIM card.' },
      { key: 'list', title: 'Tell Security Hub', how: 'Add the new one under Device checks. Under Things you own, set the old one to “No longer have it”.' },
    ],
  },
  {
    key: 'we_moved',
    title: 'We moved',
    about: 'A new home or office comes with someone else’s codes and devices. Ten small things for the first weeks.',
    finished: 'All done. The new place is yours now, its codes and Wi-Fi too.',
    steps: [
      { key: 'locks', title: 'Change the codes and locks', how: 'The front door, the alarm, the garage, the mailbox. You don’t know who still has the old ones.' },
      { key: 'router', title: 'Is there a router from the last people? Reset it', how: 'Hold the small reset button on the back for about 10 seconds. Then give it a new admin password and a new Wi-Fi password.' },
      { key: 'left_here', title: 'Reset the smart things that stayed', how: 'A doorbell, camera, lock or thermostat can still belong to the last person’s account. Reset it, then add it to yours. If that doesn’t work, unplug it.' },
      { key: 'left_there', title: 'Let go of what you left behind', how: 'Remove cameras, locks and speakers in the old place from your apps, and reset them. Otherwise the new people share them with you.' },
      { key: 'bank', title: 'Give your bank the new address first', how: 'In its app, or with the number on your card. Then your phone company, insurance, doctor and work.' },
      { key: 'mail', title: 'Have your mail sent on', how: 'Only on the post office’s own website. Copies of that site ask for much more money.' },
      { key: 'missing', title: 'Watch for mail that doesn’t come', how: 'A bank card or a bill that’s late? Call them. Someone at the old address could have it.' },
      { key: 'scams', title: 'Don’t trust messages about the move', how: '“Your package can’t be delivered”, “pay to change your address”: scammers send these to everyone, and now they sound real. Go to the company’s own site.' },
      { key: 'scan', title: 'Look at your network again', how: 'Scan on the Network page once everything is plugged in, and say what you recognize.' },
      { key: 'kit', title: 'Print a new emergency kit', how: 'The address, the internet company and who lives nearby have changed. The kit is on this page.' },
    ],
  },
]
