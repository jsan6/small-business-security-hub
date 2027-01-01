// Words for the network score. What counts and how much is the server's
// (backend/app/network_score.py).

export const PARTS: Record<string, { title: string; none: string }> = {
  setup: { title: 'Network setup', none: 'Nothing answered yet' },
  checks: { title: 'Check results', none: 'Checking your devices for open doors comes later' },
  actions: { title: 'What you’ve done here', none: 'Nothing yet' },
  weaknesses: { title: 'Known weaknesses', none: 'Comparing your devices with public lists comes later' },
}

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
    why: 'Older kinds can be broken in minutes by someone nearby.',
  },
  guest: {
    title: 'A guest network', fix: 'Turn on a guest network',
    why: 'Visitors and smart devices stay away from your computers.',
  },
  ports: { title: 'No risky doors open', fix: '', why: 'An open door is a way in.' },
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
  known: { title: 'No known weaknesses', fix: '', why: 'Known weaknesses are the first thing attackers try.' },
}
