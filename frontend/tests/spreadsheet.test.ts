// Reading a list of devices from a CSV file (src/utils/spreadsheet.ts).
import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import { cellsOf, readSheet } from '../src/utils/spreadsheet.ts'

const bytes = (text: string) => new TextEncoder().encode(text).buffer as ArrayBuffer
const read = (text: string, listed: string[] = []) => readSheet(bytes(text), listed)
const names = (text: string) => read(text).rows.map((row) => row.asset.name)

describe('Reading a spreadsheet', () => {
  test('cells with separators, quotes and line breaks inside', () => {
    assert.deepEqual(cellsOf('Name,Notes\r\n"Till, front","Says ""hello""\nin the morning"\r\n'), [
      ['Name', 'Notes'], ['Till, front', 'Says "hello"\nin the morning'], [''],
    ])
    assert.throws(() => read('Name,Notes\nTill,"never closed\nLaptop,x'), /never closed/)
  })

  test('what Excel, Numbers and Google Sheets write', () => {
    assert.deepEqual(names('\uFEFFName;Type\r\nTill;Tablet\r\n'), ['Till'])
    assert.deepEqual(names('Name\tType\nTill\tTablet'), ['Till'])
    // Excel's older CSV: é is one byte there, which isn't valid UTF-8.
    const old = new Uint8Array([...new TextEncoder().encode('Name\nCaf'), 0xe9])
    assert.equal(readSheet(old.buffer, []).rows[0].asset.name, 'Café')
  })

  test('columns in any order and by their everyday names; the rest is told and left out', () => {
    const { rows, ignored } = read('Who uses it,PASSWORD,Device Name,brand,Importance,STATUS\nMaya,hunter2,Laptop,Apple,High,Lost')
    assert.deepEqual(rows, [{ line: 2, asset: { name: 'Laptop', asset_type: 'Other', manufacturer: 'Apple', owner: 'Maya', criticality: 'high', status: 'lost' } }])
    assert.deepEqual(ignored, ['PASSWORD'])
    assert.ok(!JSON.stringify(rows).includes('hunter2'))
  })

  test('each problem names its line, and the other rows are fine', () => {
    const { rows } = read(`Name,Importance,Status,Model\nTill,,,\n,high,,\n\nPrinter,urgent,,\nRouter,,broken,\nLaptop,,,${'x'.repeat(121)}`)
    assert.deepEqual(rows.map((row) => [row.line, row.problem?.slice(0, 27) ?? '']), [
      [2, ''], [3, 'It has no name'], [5, '“urgent” isn’t one of: low,'], [6, '“broken” isn’t one of: acti'], [7, 'Model is too long (at most '],
    ])
  })

  test('names already on the list, or twice in the file, are marked', () => {
    const { rows } = read('Name\nTILL\nLaptop\nlaptop', ['Till '])
    assert.deepEqual(rows.map((row) => Boolean(row.repeated)), [true, false, true])
  })

  for (const [what, text, says] of [
    ['no name column', 'Type,Owner\nTablet,Maya', /needs a column called Name/],
    ['only headings', 'Name,Type\n\n', /nothing under the headings/],
    ['two columns for one thing', 'Name,Device\nTill,iPad', /“Name” and “Device”/],
    ['too many rows', `Name\n${'Till\n'.repeat(201)}`, /201 rows/],
    ['an Excel file', 'PK\u0003\u0004rest', /not CSV/],
    ['something else', 'Name\nTi\0ll', /doesn’t look like/],
    ['too big', `Name\n${'x'.repeat(1_000_001)}`, /over 1 MB/],
  ] as const) test(`${what}: says what to do`, () => assert.throws(() => read(text), says))
})
