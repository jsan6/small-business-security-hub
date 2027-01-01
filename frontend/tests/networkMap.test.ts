import assert from 'node:assert/strict'
import { test } from 'node:test'

import { networkMap } from '../src/utils/networkMap.ts'

const KINDS = { router: { label: 'Router' }, tv: { label: 'TV' }, extender: { label: 'Wi-Fi extender' }, unknown: { label: 'Unknown' } }
const made = (id: number, more: object = {}) =>
  ({ id, called: `Thing ${id}`, hardware: `00:00:5e:00:54:0${id}` as string | null, through: null as string | null, kind: 'tv', here: true, is_router: false, whose: null as { kind: string; id: number } | null, ...more })
const router = made(1, { kind: 'router', is_router: true })
const extender = made(2, { kind: 'extender' })
const behind = made(3, { hardware: null, through: extender.hardware })
const seen = (branches: ReturnType<typeof networkMap>['branches']) =>
  branches.map((branch) => [branch.extender?.id ?? branch.through, branch.groups.flatMap((group) => group.devices.map((device) => device.id))])

test('router, extender, and what’s behind each: every device once', () => {
  const map = networkMap([router, extender, behind, made(4)], [], 'type', KINDS)
  assert.equal(map.router?.id, 1)
  assert.deepEqual(seen(map.branches), [[2, [3]], [null, [4]]])
})

test('what didn’t answer isn’t on it, but an extender that slept still has its name', () => {
  const map = networkMap([router, { ...extender, here: false }, behind, made(4, { here: false })], [], 'type', KINDS)
  assert.deepEqual(seen(map.branches), [[2, [3]]])
})

test('behind the router itself is simply connected to it', () => {
  assert.deepEqual(seen(networkMap([router, made(3, { through: router.hardware })], [], 'type', KINDS).branches), [[null, [3]]])
})

test('an extender we don’t know, and a type this page doesn’t know', () => {
  const map = networkMap([made(3, { through: '00:00:5e:00:54:99', kind: 'from the future' })], [], 'type', KINDS)
  assert.equal(map.router, undefined)
  assert.deepEqual(map.branches.map((branch) => [branch.extender, branch.groups.map((group) => group.title)]), [[undefined, ['Unknown']]])
})

test('by person: each under whose it is, also if that person is gone', () => {
  const people = [{ kind: 'name', id: 7, name: 'Kids' }]
  const map = networkMap([router, made(3, { whose: { kind: 'name', id: 7 } }), made(4), made(5, { whose: { kind: 'member', id: 7 } })], people, 'person', KINDS)
  assert.deepEqual(map.branches[0].groups.map((group) => [group.title, group.devices.map((device) => device.id)]),
    [['Kids', [3]], ['Nobody in particular', [4, 5]]])
})
