import assert from 'node:assert/strict'
import { test } from 'node:test'
import { inMenuWords } from '../src/utils/menuWords.ts'

const SAID = [
  ['Garage camera is in Asset Inventory, and linked.', 'Garage camera is in Things you own, and linked.'],
  ['Linked to New laptop on your Devices page.', 'Linked to New laptop on your Device checks page.'],
  ['Open Devices to see how to fix each one.', 'Open Device checks to see how to fix each one.'],
  ['And 4 more on the Remediation page.', 'And 4 more on the To do page.'],
  ['2 devices marked as yours. Devices stay as they are.', '2 devices marked as yours. Devices stay as they are.'],
]

test('a household reads the names in its own menu', () => {
  for (const [office, home] of SAID) assert.equal(inMenuWords(office), home)
})
