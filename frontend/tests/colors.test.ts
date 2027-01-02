// The colours in index.css: readable in light and in dark, and the only ones in use (docs/design-system.md).
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { describe, test } from 'node:test'

const src = join(import.meta.dirname, '../src')
const css = readFileSync(join(src, 'index.css'), 'utf8')

/** The `--name: #value` lines of the first block after `start`. */
function colours(start: string) {
  const from = css.indexOf(start)
  assert.ok(from >= 0, start)
  const block = css.slice(from, css.indexOf('}', from))
  return Object.fromEntries([...block.matchAll(/--([\w-]+): (#[0-9a-f]{6});/g)].map(([, name, value]) => [name, value]))
}
const light = colours(':root {\n  color-scheme: light')
const dark = colours(':root {\n    color-scheme: dark')
const stayDark = colours('.stay-dark {')

const bright = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
function contrast(a: string, b: string) {
  const [high, low] = [bright(a), bright(b)].sort((x, y) => y - x)
  return (high + 0.05) / (low + 0.05)
}

/** Words on what's behind them: 4.5 to 1. */
const WORDS: [string, string[]][] = [
  ...['ink', 'body', 'quiet', 'link'].map((ink): [string, string[]] => [ink, ['page', 'card', 'sunken', 'raised']]),
  ...['good', 'warn', 'bad'].map((ink): [string, string[]] => [ink, ['page', 'card', 'sunken', `${ink}-soft`]]),
  ...['good', 'warn', 'bad', 'accent'].map((soft): [string, string[]] => ['ink', [`${soft}-soft`]]),
  ['link', ['accent-soft']],
  ['on-accent', ['accent', 'accent-hover']],
  ['on-warn', ['warn-fill', 'warn-hover']],
  ['on-bad', ['bad-fill']],
  ['on-risk', ['risk-high', 'risk-medium', 'risk-low']],
]
/** Shapes that have to be seen: 3 to 1. */
const SHAPES = ['risk-critical', 'risk-high', 'risk-medium', 'risk-low', 'chart', 'good-fill']

describe('Colors', () => {
  for (const [name, set] of [['light', light], ['dark', dark]] as const) {
    test(`words and shapes can be seen in ${name}`, () => {
      const faint: string[] = []
      for (const [ink, grounds] of WORDS) for (const ground of grounds) {
        const found = contrast(set[ink], set[ground])
        if (found < 4.5) faint.push(`${ink} on ${ground}: ${found.toFixed(2)}`)
      }
      for (const shape of SHAPES) if (contrast(set[shape], set.card) < 3) faint.push(`${shape} on card: ${contrast(set[shape], set.card).toFixed(2)}`)
      if (contrast(set['line-strong'], set.card) < 2.5) faint.push('line-strong on card')
      assert.deepEqual(faint, [])
    })
  }

  test('dark is the same set of names as light, and the same in both places', () => {
    assert.ok(Object.keys(light).length > 35)
    assert.deepEqual(Object.keys(dark), Object.keys(light))
    assert.deepEqual(stayDark, dark)
  })

  test('pages use the names, not Tailwind’s palette or a colour of their own', () => {
    const PALETTE = /(?<![\w-])(?:text|bg|border|divide|ring|accent|outline|decoration|placeholder|fill|stroke|from|to|via|shadow)(?:-[trblxy])?-(?:(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d+|white\b|\[#)/g
    const found: string[] = []
    for (const file of readdirSync(src, { recursive: true, encoding: 'utf8' })) {
      if (!/\.tsx?$/.test(file)) continue
      const text = readFileSync(join(src, file), 'utf8')
      for (const [match] of text.matchAll(PALETTE)) found.push(`${file}: ${match}`)
      // Two pictures draw their own sky: the Fortress and the Wrapped cards.
      if (!/(Fortress|Wrapped)\.tsx$/.test(file)) for (const [match] of text.matchAll(/(?<!&)#[0-9a-f]{6}\b/gi)) if (!/ffffff/.test(match)) found.push(`${file}: ${match}`)
    }
    assert.deepEqual(found, [])
  })
})
