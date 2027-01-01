interface Entry {
  action: string
  actor_email: string | null
  actor_user_id: number | null
  ip_address: string | null
  user_agent: string | null
}

/** Who did it, for an entry in the audit log. Not everything is done by someone who's signed in. */
export function whoDid(event: Entry): string {
  if (event.actor_email) {
    return `By ${event.actor_email}${event.actor_user_id === null && event.action !== 'auth.login_failed' ? ' (account removed)' : ''}`
  }
  if (event.user_agent === 'command line (app.manage)') return 'By the command line on the server'
  if (event.action === 'device.pair') return 'By the device itself, with a pairing code'
  // Sign-in entries lose their address after 90 days, so without one they may still be someone's.
  if (event.ip_address || event.action.startsWith('auth.')) return 'By someone who wasn’t signed in'
  return 'By Security Hub itself'
}
