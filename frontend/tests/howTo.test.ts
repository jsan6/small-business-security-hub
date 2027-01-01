// "Show me how": every checklist item has steps, and links go only to official sites.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { CATALOGS } from '../src/data/controls.ts'
import { HOW_TO, OFFICIAL_SITES } from '../src/data/howTo.ts'

const keys = Object.values(CATALOGS).flatMap((catalog) => catalog.controls.map((control) => control.key))

test('every checklist item has steps and an official link, and there are no leftovers', () => {
  assert.deepEqual(Object.keys(HOW_TO).sort(), [...keys].sort())
  for (const key of keys) {
    assert.ok(HOW_TO[key].steps.length >= 2 && HOW_TO[key].steps.length <= 6, `${key}: 2 to 6 steps`)
    assert.ok(HOW_TO[key].links.length >= 1, `${key}: at least one link`)
    for (const { text } of HOW_TO[key].steps) assert.ok(text.length <= 220, `${key}: too long: ${text}`)
  }
})

test('links are https, to official sites, and carry nothing about the person', () => {
  for (const [key, { links }] of Object.entries(HOW_TO)) {
    for (const { url } of links) {
      const { protocol, hostname, search, hash } = new URL(url)
      assert.equal(protocol, 'https:', key)
      assert.ok(OFFICIAL_SITES.includes(hostname), `${key}: ${hostname} isn't on the list`)
      assert.equal(search + hash, '', key)
    }
    assert.equal(new Set(links.map((link) => link.url)).size, links.length, `${key}: the same link twice`)
  }
})
