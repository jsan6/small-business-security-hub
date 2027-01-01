// Words for the network score. What counts and how much is the server's
// (backend/app/network_score.py).

export const PARTS: Record<string, { title: string; none: string }> = {
  setup: { title: 'Network setup', none: 'Nothing answered yet' },
  checks: { title: 'Check results', none: 'Open Details of a device of yours to check which doors are open' },
  actions: { title: 'What you’ve done here', none: 'Nothing yet' },
  weaknesses: { title: 'Known weaknesses', none: 'This Security Hub doesn’t have the public list to compare your devices with' },
}

/** There is a list, but nothing to compare with it. */
export const NO_MODELS = 'None of your devices tells us its exact model, so there’s nothing to compare'

interface CheckWords {
  title: string
  /** As something to do: "Change your router's admin password". */
  fix: string
  /** Why it counts. */
  why: string
}

export const CHECKS: Record<string, CheckWords> = {
  admin_password: {
    title: 'Router’s admin password changed', fix: 'Change your router’s admin password',
    why: 'Whoever knows it can change everything on your network.',
  },
  updates: {
    title: 'Router gets updates', fix: 'Update your router, and turn on automatic updates',
    why: 'Your router faces the internet all day.',
  },
  wifi_security: {
    title: 'Wi-Fi uses WPA2 or WPA3', fix: 'Set your Wi-Fi’s security to WPA2 or WPA3',
    why: 'Someone nearby can get past the older kinds.',
  },
  guest: {
    title: 'A guest network', fix: 'Turn on a guest network',
    why: 'Visitors and smart devices stay away from your computers.',
  },
  upnp: {
    title: 'Router’s UPnP off', fix: 'Turn off UPnP on your router',
    why: 'With it on, any device here can open a way in from the internet without asking you.',
  },
  wps: {
    title: 'Router’s WPS off', fix: 'Turn off WPS, or its PIN, on your router',
    why: 'Its PIN can be guessed by someone nearby, whatever your Wi-Fi password is.',
  },
  file_sharing: {
    title: 'Router shares no files', fix: 'Turn off file sharing on your router',
    why: 'A way to your files that’s easy to forget.',
  },
  ports: {
    title: 'Checked devices without a risky door open', fix: 'Close the open door on',
    why: 'An open door is a way in. Only devices you had checked count.',
  },
  looked: {
    title: 'Devices you’ve looked at', fix: 'Look at the devices you haven’t yet',
    why: 'You can only spot a stranger if you know who belongs.',
  },
  not_mine: {
    title: 'Steps finished for what isn’t yours', fix: 'Finish the steps for',
    why: 'Until then it can still be on your network.',
  },
  checklists: {
    title: 'Steps done for your devices', fix: 'Do the steps for',
    why: 'Updates and good passwords are what help most for a single device.',
  },
  known: {
    title: 'Models without a known weakness', fix: 'Update',
    why: 'Known weaknesses are the first thing attackers try. Only devices that tell us their model can be compared.',
  },
}
