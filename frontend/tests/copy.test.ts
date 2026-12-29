// Tests for src/utils/copy.ts, run by Node's built-in runner (npm run test).
// Fake browser objects stand in for navigator and document.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { COPIED_MESSAGE, COPY_FAILED_MESSAGE, copyOrSelect, copyText, type CopyEnvironment } from '../src/utils/copy.ts'

function fakeDocument({ execCommandWorks }: { execCommandWorks: boolean }) {
  const log: string[] = []
  const selected: unknown[] = []
  const body = {
    children: [] as unknown[],
    appendChild(node: unknown) { this.children.push(node); log.push('append') },
    removeChild(node: unknown) { this.children = this.children.filter((child) => child !== node); log.push('remove') },
  }
  const doc = {
    body,
    createElement() {
      return {
        value: '',
        style: {} as Record<string, string>,
        setAttribute() {},
        focus() { log.push('focus') },
        select() { log.push('select') },
        setSelectionRange() {},
      }
    },
    execCommand(command: string) {
      log.push(`execCommand:${command}`)
      return execCommandWorks
    },
    createRange() {
      return { selectNodeContents(node: unknown) { selected.push(node) } }
    },
    getSelection() {
      return { removeAllRanges() { log.push('clear selection') }, addRange() { log.push('add range') } }
    },
  }
  return { doc: doc as unknown as Document, log, selected, body }
}

test('uses the clipboard when it is there', async () => {
  const written: string[] = []
  const { doc, log } = fakeDocument({ execCommandWorks: true })
  const env: CopyEnvironment = {
    navigator: { clipboard: { writeText: async (text) => { written.push(text) } } },
    document: doc,
    isSecureContext: true,
  }
  assert.equal(await copyText('ABCD EFGH', env), 'clipboard')
  assert.deepEqual(written, ['ABCD EFGH'])
  assert.deepEqual(log, [], 'no fallback needed')
})

test('falls back to a selected text box when the clipboard is missing (plain http)', async () => {
  const { doc, log, body } = fakeDocument({ execCommandWorks: true })
  const env: CopyEnvironment = { navigator: {}, document: doc, isSecureContext: false }
  assert.equal(await copyText('7KQ4-M2XD-9WPH', env), 'fallback')
  assert.ok(log.includes('execCommand:copy'))
  assert.equal(body.children.length, 0, 'the hidden text box is removed again')
  const { message } = await copyOrSelect('7KQ4-M2XD-9WPH', null, env)
  assert.equal(message, COPIED_MESSAGE)
})

test('falls back when the clipboard refuses', async () => {
  const { doc } = fakeDocument({ execCommandWorks: true })
  const env: CopyEnvironment = {
    navigator: { clipboard: { writeText: async () => { throw new Error('not allowed') } } },
    document: doc,
    isSecureContext: true,
  }
  assert.equal(await copyText('x', env), 'fallback')
})

test('when both fail, says so and selects the text on screen', async () => {
  const { doc, log, selected } = fakeDocument({ execCommandWorks: false })
  const env: CopyEnvironment = { navigator: {}, document: doc, isSecureContext: false }
  const onScreen = { id: 'the key shown on the page' } as unknown as Element
  const { result, message } = await copyOrSelect('ABCD EFGH', onScreen, env)
  assert.equal(result, 'failed')
  assert.equal(message, COPY_FAILED_MESSAGE)
  assert.match(message, /press and hold, then choose Copy/)
  assert.deepEqual(selected, [onScreen], 'the visible text is selected')
  assert.ok(log.includes('add range'))
})

test('never claims success it did not get', async () => {
  const env: CopyEnvironment = { navigator: {}, document: undefined, isSecureContext: false }
  assert.equal(await copyText('x', env), 'failed')
})
