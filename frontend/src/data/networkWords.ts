// The Network page's wording, for a home and for a workplace.

import type { WorkspaceProfile } from './controls'

export const NETWORK_WORDS: Record<WorkspaceProfile, {
  intro: string
  /** "This is my ..." */
  mine: string
  /** "wasn't on your ..." */
  yours: string
  wifi: string
  others: string
}> = {
  personal: {
    intro: 'See what’s connected to your home Wi-Fi, and protect it one step at a time.',
    mine: 'my home network',
    yours: 'your home network',
    wifi: 'your home Wi-Fi',
    others: 'the people you live with',
  },
  business: {
    intro: 'See what’s connected to your office network, and protect it one step at a time.',
    mine: 'our office network',
    yours: 'your office network',
    wifi: 'your office network',
    others: 'your team',
  },
}

/** Why a scan didn't happen. `home`: "your home network". */
export function scanProblem(problem: string | null, home: string): { title: string; what: string } {
  switch (problem) {
    case 'not_home':
      return {
        title: `Your Mac wasn’t on ${home}, so it didn’t scan.`,
        what: 'It only ever scans the network you said is yours. Try again when it’s back.',
      }
    case 'moved':
      return { title: 'Your Mac changed networks during the scan.', what: 'What it had found was thrown away, to be safe. Try again.' }
    case 'vpn':
      return { title: 'A VPN is on, so your Mac didn’t scan.', what: 'Turn the VPN off on your Mac, scan, then turn it on again.' }
    case 'offline':
      return { title: 'Your Mac isn’t connected to a network it can scan.', what: 'Connect it to your Wi-Fi or with a cable, then try again.' }
    case 'router_unknown':
      return { title: 'Your Mac couldn’t tell which router it’s connected to.', what: 'Turn its Wi-Fi off and on, wait a minute, then try again.' }
    case 'no_permission':
      return { title: 'macOS didn’t let the checker look for devices.', what: '' }
    case 'too_soon':
      return { title: 'Your Mac scanned a moment ago.', what: 'It waits five minutes between scans, so your devices aren’t bothered. Try again soon.' }
    default:
      return {
        title: 'Your Mac didn’t answer.',
        what: 'It was probably asleep, closed or off. Wake it up, keep it open, and try again.',
      }
  }
}
