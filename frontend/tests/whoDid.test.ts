import assert from 'node:assert/strict'
import { test } from 'node:test'
import { whoDid } from '../src/utils/whoDid.ts'

const entry = (more: Partial<Parameters<typeof whoDid>[0]>) => ({ action: 'asset.create', actor_email: null, actor_user_id: null, ip_address: null, user_agent: null, ...more })

test('the audit log blames nobody for what they didn’t do', () => {
  for (const [what, says] of [
    [{ actor_email: 'pat@example.com', actor_user_id: 1 }, 'By pat@example.com'],
    [{ actor_email: 'pat@example.com' }, 'By pat@example.com (account removed)'],
    [{ action: 'auth.login_failed', actor_email: 'pat@example.com' }, 'By pat@example.com'],
    [{ action: 'user.update', user_agent: 'command line (app.manage)' }, 'By the command line on the server'],
    [{ action: 'device.pair', ip_address: '192.0.2.1', user_agent: 'SecurityHubChecker' }, 'By the device itself, with a pairing code'],
    [{ action: 'email.unsubscribe', ip_address: '192.0.2.1', user_agent: 'Mail' }, 'By someone who wasn’t signed in'],
    [{ action: 'auth.login_failed', ip_address: '192.0.2.1' }, 'By someone who wasn’t signed in'],
    [{ action: 'auth.login_failed' }, 'By someone who wasn’t signed in'],
    [{ action: 'email.summary_sent', user_agent: 'weekly email summary' }, 'By Security Hub itself'],
    [{ action: 'domain.verification_lost' }, 'By Security Hub itself'],
  ] as const) assert.equal(whoDid(entry(what)), says, JSON.stringify(what))
})
