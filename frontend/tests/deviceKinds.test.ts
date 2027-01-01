// Every type of device reads naturally on the page, sure or guessed (src/data/deviceKinds.ts).
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

// The file also picks icons, which need a browser's modules: only the names and the sentence are read here.
const source = readFileSync(new URL('../src/data/deviceKinds.ts', import.meta.url), 'utf8')
const labels = Object.fromEntries([...source.matchAll(/^ {2}(\w+): \{ label: '([^']+)'/gm)].map(([, kind, label]) => [kind, label]))

test('the names are the same as the server’s', () => {
  const server = readFileSync(new URL('../../backend/app/network_types.py', import.meta.url), 'utf8')
  const theirs = server.slice(server.indexOf('KINDS = {'), server.indexOf('}', server.indexOf('KINDS = {')))
  assert.deepEqual(labels, Object.fromEntries([...theirs.matchAll(/"(\w+)": "([^"]+)"/g)].map(([, kind, label]) => [kind, label])))
  assert.equal(Object.keys(labels).length, 22)
})

test('no name is something you can’t have one of', () => {
  for (const [kind, label] of Object.entries(labels)) assert.doesNotMatch(label, /^(Storage|Lighting|Audio|Network|Security)$/, kind)
})
