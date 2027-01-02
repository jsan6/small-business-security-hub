// Tests for src/utils/apiError.ts, run by Node's built-in runner (npm run test).
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { test } from 'node:test'
import axios, { AxiosError, CanceledError } from 'axios'
import { errorText, messageUnlessUnreachable, wasRefused } from '../src/utils/apiError.ts'

const FRIENDLY = 'Couldn’t reach Security Hub. Check your connection and try again.'
const DEVELOPER = 'We couldn’t reach the API. Check that the backend is running.'

function answered(status: number, data: unknown) {
  return new AxiosError('failed', 'ERR_BAD_RESPONSE', undefined, {}, {
    status, data, statusText: '', headers: {}, config: {} as never,
  })
}

const fails = (request: Promise<unknown>) => request.then(() => assert.fail('should fail'), (error: unknown) => error)

test('a stopped server gets the friendly message in production and the developer one in development', async () => {
  const server = createServer()
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  const { port } = server.address() as AddressInfo
  await new Promise((resolve) => server.close(resolve))

  const error = await fails(axios.get(`http://127.0.0.1:${port}/`))
  assert.equal(errorText(error, 'fallback', false), FRIENDLY)
  assert.equal(errorText(error, 'fallback', true), DEVELOPER)
})

test('so does a server that never answers', async () => {
  const server = createServer(() => { /* no answer */ })
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  const { port } = server.address() as AddressInfo
  try {
    const error = await fails(axios.get(`http://127.0.0.1:${port}/`, { timeout: 50 }))
    assert.equal(errorText(error, 'fallback', false), FRIENDLY)
    assert.equal(errorText(error, 'fallback', true), DEVELOPER)
  } finally {
    server.closeAllConnections()
    server.close()
  }
})

test('normal errors keep their own message in both', () => {
  for (const dev of [false, true]) {
    assert.equal(errorText(answered(401, { detail: 'Incorrect email or password' }), 'x', dev), 'Incorrect email or password')
    assert.equal(errorText(answered(409, { detail: { message: 'Already there' } }), 'x', dev), 'Already there')
    assert.equal(errorText(answered(422, { detail: [{ msg: 'Too short' }] }), 'x', dev), 'Too short')
    assert.equal(errorText(answered(500, 'Internal Server Error'), 'Could not save.', dev), 'Could not save.')
    assert.equal(errorText(new Error('bug'), 'Could not save.', dev), 'Could not save.')
    assert.equal(errorText(new CanceledError(), 'Could not save.', dev), 'Could not save.')
  }
})

test('the empty 5xx Vite sends for a stopped backend counts as unreachable only in development', () => {
  assert.equal(errorText(answered(500, ''), 'fallback', true), DEVELOPER)
  assert.equal(errorText(answered(500, ''), 'fallback', false), 'fallback')
})

test('pages with their own wording say it for answered errors, and the shared message for no answer', () => {
  const noAnswer = new AxiosError('Network Error', 'ERR_NETWORK')
  assert.equal(messageUnlessUnreachable(noAnswer, 'Unable to load risks.', false), FRIENDLY)
  assert.equal(messageUnlessUnreachable(noAnswer, 'Unable to load risks.', true), DEVELOPER)
  assert.equal(messageUnlessUnreachable(answered(422, { detail: 'x' }), 'Unable to load risks.', false), 'Unable to load risks.')
})

test('only a real no counts as refused', () => {
  for (const status of [400, 403, 404, 409, 410, 422]) assert.ok(wasRefused(answered(status, { detail: 'x' })), String(status))
  for (const status of [429, 500, 502, 503]) assert.ok(!wasRefused(answered(status, { detail: 'x' })), String(status))
  assert.ok(!wasRefused(new AxiosError('Network Error', 'ERR_NETWORK')))
  assert.ok(!wasRefused(new Error('bug')))
})
