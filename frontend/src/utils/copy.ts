// Copying text, for every Copy button in the app.
//
// navigator.clipboard only exists on secure pages (HTTPS or localhost). On a
// plain http:// address, such as a phone on home Wi-Fi, it's missing, so a
// copy that only used it would quietly do nothing. Order of tries:
//   1. navigator.clipboard.writeText
//   2. select a hidden text box and document.execCommand('copy')
//   3. select the text on screen and tell the person to copy it by hand
//
// The browser objects are passed in (defaulting to the real ones) so
// tests/copy.test.ts can check each path without a browser.

export type CopyResult = 'clipboard' | 'fallback' | 'failed'

export const COPIED_MESSAGE = 'Copied'
export const COPY_FAILED_MESSAGE =
  'Couldn’t copy automatically. The text is selected: press and hold, then choose Copy.'

export interface CopyEnvironment {
  navigator?: { clipboard?: { writeText?: (text: string) => Promise<void> } }
  document?: Document
  isSecureContext?: boolean
}

function browser(): CopyEnvironment {
  return {
    navigator: typeof navigator === 'undefined' ? undefined : navigator,
    document: typeof document === 'undefined' ? undefined : document,
    isSecureContext: typeof window === 'undefined' ? undefined : window.isSecureContext,
  }
}

function copyWithTextBox(text: string, doc: Document): boolean {
  const box = doc.createElement('textarea')
  box.value = text
  box.setAttribute('readonly', '')
  // Off screen but selectable; 16px stops iOS zooming in.
  box.style.position = 'fixed'
  box.style.top = '0'
  box.style.left = '-9999px'
  box.style.fontSize = '16px'
  doc.body.appendChild(box)
  try {
    box.focus()
    box.select()
    box.setSelectionRange(0, text.length)
    return doc.execCommand('copy')
  } catch {
    return false
  } finally {
    doc.body.removeChild(box)
  }
}

/** Copy text to the clipboard. Says which way worked, or 'failed'. */
export async function copyText(text: string, env: CopyEnvironment = browser()): Promise<CopyResult> {
  const writeText = env.navigator?.clipboard?.writeText
  if (writeText && env.isSecureContext !== false) {
    try {
      await writeText.call(env.navigator!.clipboard, text)
      return 'clipboard'
    } catch {
      // Refused (no permission, or not a user action): try the text box.
    }
  }
  if (env.document && copyWithTextBox(text, env.document)) return 'fallback'
  return 'failed'
}

/** Select everything inside an element, so it can be copied by hand. */
export function selectContents(element: Element, doc: Document = document): void {
  const selection = doc.getSelection?.()
  if (!selection) return
  const range = doc.createRange()
  range.selectNodeContents(element)
  selection.removeAllRanges()
  selection.addRange(range)
}

/**
 * Copy, and if that fails, select the visible text instead.
 * Returns the message to show: "Copied", or how to copy by hand.
 */
export async function copyOrSelect(
  text: string,
  visible: Element | null,
  env: CopyEnvironment = browser(),
): Promise<{ result: CopyResult; message: string }> {
  const result = await copyText(text, env)
  if (result !== 'failed') return { result, message: COPIED_MESSAGE }
  if (visible && env.document) selectContents(visible, env.document)
  return { result, message: COPY_FAILED_MESSAGE }
}
