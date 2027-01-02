// The demo's answers: dates that move with today, changes refused, and no way to a server.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { InternalAxiosRequestConfig } from 'axios'
import { answerFrom, memoryStorage, movedTo, REFUSED } from '../src/demo/demo.ts'

const ask = (method: string, url: string, recording = '{"/tasks":[{"id":1}],"/wrapped":{"month":"2026-12"}}', more = {}) =>
  answerFrom(recording)({ method, url, ...more } as InternalAxiosRequestConfig)

test('dates in numbers and in words move by the same number of days', () => {
  const text = '{"due_date":"2026-12-31","at":"2027-01-01T09:00:00Z","say":"Due December 31, 2026, seen Dec 30, 2026"}'
  assert.equal(movedTo(text, '2027-01-01'), text)
  assert.equal(movedTo(text, '2027-03-02'), '{"due_date":"2027-03-01","at":"2027-03-02T09:00:00Z","say":"Due March 1, 2027, seen Feb 28, 2027"}')
})

test('what isn’t a date stays as it is', () => {
  const text = '{"name":"Model 2027-01-01b","version":"26.2.1","say":"Room 12, 2026"}'
  assert.equal(movedTo(text, '2028-06-15'), text)
})

test('reading is answered from the recording, and every time anew', async () => {
  const adapter = answerFrom('{"/tasks":[{"id":1}]}')
  const first = await adapter({ method: 'get', url: '/tasks' } as InternalAxiosRequestConfig)
  first.data.push('changed by the page')
  assert.deepEqual((await adapter({ method: 'get', url: '/tasks' } as InternalAxiosRequestConfig)).data, [{ id: 1 }])
})

test('every kind of change is refused, with a reason', async () => {
  for (const method of ['post', 'put', 'patch', 'delete']) {
    await assert.rejects(ask(method, '/tasks'), (error: { response: { status: number; data: { detail: string } } }) =>
      error.response.status === 403 && error.response.data.detail === REFUSED)
  }
})

test('what wasn’t recorded isn’t looked for anywhere else', async () => {
  for (const url of ['/nothing', 'https://example.com/', '/toString', '/__proto__']) {
    await assert.rejects(ask('get', url), (error: { response: { status: number } }) => error.response.status === 404)
  }
})

test('the pretend storage behaves like the browser’s', () => {
  const store = memoryStorage()
  store.setItem('a', '1')
  assert.deepEqual([store.getItem('a'), store.getItem('b'), store.length, store.key(0)], ['1', null, 1, 'a'])
  store.removeItem('a')
  assert.equal(store.length, 0)
})
