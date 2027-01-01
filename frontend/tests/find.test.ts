import assert from 'node:assert/strict'
import { test } from 'node:test'
import { hasWords } from '../src/utils/find.ts'

test('every word, in any order, in any of the texts', () => {
  assert.ok(hasWords('pat phone', 'Pat’s phone', 'iPhone'))
  assert.ok(hasWords('IPHONE pat', 'Pat’s phone', 'iPhone'))
  assert.ok(hasWords("pat's", 'Pat’s phone'))
  assert.ok(!hasWords('pat ipad', 'Pat’s phone', 'iPhone'))
})

test('nothing typed finds everything, and a missing text is no trouble', () => {
  assert.ok(hasWords('  ', 'Anything'))
  assert.ok(hasWords('a', null, undefined, 'A'))
  assert.ok(!hasWords('null', null, 'A'))
})
