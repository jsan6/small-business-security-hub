// The help pages (docs/help/*.md): each page in the menu has one, all are listed,
// and every button they name in bold is really in the app.
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { test } from 'node:test'
import { blocks, HELP_FOR, HELP_GROUPS, pieces, titleOf } from '../src/utils/help.ts'

const DOCS = new URL('../../docs/help/', import.meta.url)
const PAGES = readdirSync(DOCS).filter((name) => name.endsWith('.md')).map((name) => ({ slug: name.slice(0, -3), text: readFileSync(new URL(name, DOCS), 'utf8') }))

const SRC = new URL('../src/', import.meta.url)
const source = readdirSync(SRC, { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name) && !/utils\/help\.ts$/.test(name))
  .map((name) => readFileSync(new URL(name, SRC), 'utf8')).join('\n').replaceAll('&apos;', "'").replaceAll('’', "'").replace(/\s+/g, ' ')

/** Bold, but not word for word in the code. */
const PUT_TOGETHER = new Set([
  'Show details', 'Show 2 changes', // “Show” or “Hide”, and how many
  'Check this PC', // “Check this” and what you hold
  'Save your recovery codes.', // advice, not a button
])

test('every help page is in the list, once, and every one listed is there', () => {
  assert.deepEqual(HELP_GROUPS.flatMap((group) => group.pages).sort(), PAGES.map((page) => page.slug).sort())
})

test('every page in the menu has its help page', () => {
  const menu = [...readFileSync(new URL('App.tsx', SRC), 'utf8').matchAll(/\{ label: '([^']+)', icon: [^}]+\}/g)].filter((item) => !item[0].includes('adminOnly')).map((item) => item[1])
  assert.ok(menu.length > 10)
  for (const label of [...menu, 'I think I got hacked']) assert.ok(PAGES.some((page) => page.slug === HELP_FOR[label]), label)
})

for (const { slug, text } of PAGES) {
  test(`${slug}: short, one title, and only what the page can show`, () => {
    const found = blocks(text)
    assert.equal(found[0].kind, 'h1')
    assert.equal(found.filter((block) => block.kind === 'h1').length, 1)
    assert.ok(titleOf(text))
    assert.ok(text.split(/\s+/).length < 260, 'too long for a short page')
    for (const words of found.flatMap((block) => 'items' in block ? block.items : [block.text])) {
      assert.equal(pieces(words).length % 2, 1, `bold that isn't closed: ${words}`)
      assert.ok(!/[[\]`<>|_]|https?:|(^|\s)[*#]/.test(words.replaceAll('**', '')), `can't be shown: ${words}`)
    }
  })

  test(`${slug}: what it calls a button is in the app`, () => {
    for (const [, bold] of text.matchAll(/\*\*([^*]+)\*\*/g)) {
      if (!PUT_TOGETHER.has(bold)) assert.ok(source.includes(bold.replace(/[.:]$/, '').replaceAll('’', "'")), bold)
    }
  })
}

test('reads headings, paragraphs, lists and bold', () => {
  assert.deepEqual(blocks('# A\n\nOne\ntwo.\n\n## B\n\n1. x\n2. y\n\n- z'), [
    { kind: 'h1', text: 'A' }, { kind: 'p', text: 'One two.' }, { kind: 'h2', text: 'B' }, { kind: 'ol', items: ['x', 'y'] }, { kind: 'ul', items: ['z'] },
  ])
  assert.deepEqual(pieces('Press **Done** now'), ['Press ', 'Done', ' now'])
})
