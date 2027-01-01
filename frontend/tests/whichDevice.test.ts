import assert from 'node:assert/strict'
import { test } from 'node:test'

import { result, startHunt, stillGoing, type Hunt } from '../src/utils/whichDevice.ts'

type Page = Parameters<typeof startHunt>[0]
type Device = Page['devices'][number]
const made = (id: number, more: object = {}) => ({ id, kind: 'plug', here: true, is_router: false, computer: null, ...more }) as Device
const scan = (id: number, state = 'done') => ({ id, state }) as NonNullable<Page['scan']>
const NOW = 1_800_000_000_000

const page = (devices: Device[], last = 1, latest = scan(last)): Page =>
  ({ agreed_at: 'then', device_id: 9, devices, scan: latest, last_done: scan(last) })
const router = made(1, { kind: 'router', is_router: true })
const mac = made(2, { kind: 'computer', computer: { id: 9, name: 'The Mac' } })
const gone = (id: number, more: object = {}) => made(id, { here: false, ...more })
const seen = (hunt: Hunt, now: Page) => {
  const found = result(hunt, now)
  return found.state === 'seen' ? [found.went.map((device) => device.id), found.carried] : found.state
}

test('starts with what’s here, without the router and the Mac that scans', () => {
  assert.deepEqual(startHunt(page([router, mac, made(3), gone(4)]), NOW).among, [3])
})

test('says what went away, and not what was away before', () => {
  const hunt = { ...startHunt(page([router, mac, made(3), made(4), gone(5)]), NOW), scan: 2 }
  assert.deepEqual(seen(hunt, page([gone(1, { is_router: true }), mac, gone(3), made(4), gone(5)], 2)), [[3], 0])
  assert.deepEqual(seen(hunt, page([router, mac, made(3), made(4), gone(5)], 2)), [[], 0])
})

test('only the scan that was asked for counts', () => {
  const hunt = startHunt(page([made(3)]), NOW)
  // A scan by itself, before anyone said it's off.
  assert.equal(seen(hunt, page([gone(3)], 2)), 'ask')
  const asked = { ...hunt, scan: 3 }
  assert.equal(seen(asked, page([gone(3)], 2, scan(3, 'waiting'))), 'looking')
  assert.equal(seen(asked, page([gone(3)], 2, scan(3, 'problem'))), 'failed')
  // Another one took its place.
  assert.deepEqual(seen(asked, page([gone(3)], 4)), [[3], 0])
  // It worked, and a later one didn't.
  assert.deepEqual(seen(asked, page([gone(3)], 3, scan(4, 'problem'))), [[3], 0])
})

test('phones, tablets, watches and computers are only counted, an unknown device is named', () => {
  const hunt = { ...startHunt(page([3, 4, 5, 6, 7].map((id) => made(id))), NOW), scan: 2 }
  const now = page(['phone', 'tablet', 'watch', 'computer', 'unknown'].map((kind, n) => gone(n + 3, { kind })), 2)
  assert.deepEqual(seen(hunt, now), [[7], 4])
})

test('turned on again: what came back, out of what went away', () => {
  const hunt: Hunt = { ...startHunt(page([made(3), made(4), made(5)]), NOW), stage: 'on', among: [3, 4], scan: 3 }
  assert.deepEqual(seen(hunt, page([made(3), gone(4), made(5), made(6)], 3)), [[3], 0])
})

test('over when scanning is off, it’s another network, or half a day later', () => {
  const now = page([made(3)])
  const hunt = startHunt(now, NOW)
  assert.ok(stillGoing(hunt, now, NOW + 60 * 60 * 1000))
  assert.ok(!stillGoing(hunt, now, NOW + 13 * 60 * 60 * 1000))
  assert.ok(!stillGoing(hunt, { ...now, agreed_at: 'later' }, NOW))
  assert.ok(!stillGoing(hunt, { ...now, agreed_at: null }, NOW))
})
