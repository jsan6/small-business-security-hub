// Finds what keeps someone from using a page: words too faint or too small to
// read, controls without a name, headings out of order, targets too small to
// hit. Runs inside the page; an empty list means nothing was found.
export const AUDIT = `(() => {
  const found = new Set()
  // A button still fading in from “disabled” would look too faint. Endless animations can't be finished.
  for (const moving of document.getAnimations()) { try { moving.finish() } catch { /* endless */ } }
  const shown = (e) => {
    const box = e.getBoundingClientRect(), fold = e.closest('details:not([open])')
    return box.width > 1 && box.height > 1 && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[aria-hidden=true], [inert]')
      && (!fold || fold.querySelector('summary')?.contains(e))
  }
  // The browser works out any colour, however it's written.
  const paint = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true })
  const colour = (value) => {
    paint.clearRect(0, 0, 1, 1); paint.fillStyle = value; paint.fillRect(0, 0, 1, 1)
    const [r, g, b, a] = paint.getImageData(0, 0, 1, 1).data
    return [r, g, b, a / 255]
  }
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1)
  const behind = (e) => {
    const layers = []
    for (let at = e; at; at = at.parentElement) {
      const style = getComputedStyle(at)
      if (style.backgroundImage !== 'none') return null // a picture or gradient: looked at by hand
      const layer = colour(style.backgroundColor)
      if (layer[3] > 0) layers.push(layer)
      if (layer[3] === 1) break
    }
    return layers.reduceRight((under, layer) => over(layer, under), [8, 13, 24, 1])
  }
  const light = (c) => { const [r, g, b] = c.map((v) => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
  const contrast = (a, b) => { const [high, low] = [light(a), light(b)].sort((x, y) => y - x); return (high + 0.05) / (low + 0.05) }
  const name = (e) => (e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') ?? '').split(' ').map((id) => document.getElementById(id)?.textContent ?? '').join(' ')
    || [...(e.labels ?? [])].map((label) => label.textContent).join(' ') || (/^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName) ? '' : e.textContent) || e.title || '').trim()
  const called = (e) => e.tagName.toLowerCase() + ' “' + (name(e) || e.placeholder || e.outerHTML).slice(0, 60) + '”'

  for (const e of document.querySelectorAll('body *')) {
    const words = [...e.childNodes].some((node) => node.nodeType === 3 && node.textContent.trim())
    if (!words || e.closest('svg, :disabled') || !shown(e)) continue
    const style = getComputedStyle(e), size = parseFloat(style.fontSize), under = behind(e)
    if (size < 12) found.add('smaller than 12 pixels: ' + called(e))
    let see = 1
    for (let at = e; at; at = at.parentElement) see *= Number(getComputedStyle(at).opacity)
    const ink = colour(style.color); ink[3] *= see
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700)
    if (under && contrast(over(ink, under), under) < (large ? 3 : 4.5)) found.add('too faint: ' + called(e))
  }
  for (const e of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, summary')) {
    if (!shown(e)) continue
    if (!name(e)) found.add('no name: ' + called(e))
    const { width, height } = e.getBoundingClientRect()
    // On a phone a finger has to hit it: 44 pixels. A link that looks like a button counts as one.
    const button = e.tagName !== 'A' || (parseFloat(getComputedStyle(e).paddingTop) > 4 && getComputedStyle(e).display !== 'inline')
    const ticked = /radio|checkbox/.test(e.type) && e.labels?.[0]?.getBoundingClientRect()
    if (innerWidth <= 640 && button && !e.closest('.sr-only')) {
      const box = ticked || { width, height }
      if (box.width < 43.9 || box.height < 43.9) { found.add('too small for a finger, ' + Math.round(box.width) + ' by ' + Math.round(box.height) + ': ' + called(e)); continue }
    }
    // A link inside a sentence is as tall as its line.
    if ((width < 23.9 || height < 23.9) && !e.closest('p, li, label, footer') && !/radio|checkbox/.test(e.type)) found.add('hard to hit, ' + Math.round(width) + ' by ' + Math.round(height) + ': ' + called(e))
  }
  for (const e of document.querySelectorAll('.btn')) {
    const icon = e.querySelector(':scope > svg'), words = [...e.childNodes].find((node) => node.nodeType === 3 && node.textContent.trim())
    if (!icon || !words || !shown(e)) continue
    const range = document.createRange(); range.selectNodeContents(words)
    const a = icon.getBoundingClientRect(), b = range.getBoundingClientRect()
    if (Math.max(b.left - a.right, a.left - b.right) > 24) found.add('the icon is far from its words: ' + called(e))
  }
  const dialog = document.querySelector('dialog[open]')
  const levels = [...document.querySelectorAll('h1, h2, h3, h4')].filter((e) => shown(e) && !e.closest('dialog')).map((e) => Number(e.tagName[1]))
  if (levels.filter((level) => level === 1).length !== 1) found.add('needs one main heading, has ' + levels.filter((level) => level === 1).length)
  levels.forEach((level, i) => { if (i && level > levels[i - 1] + 1) found.add('heading level skipped: ' + levels[i - 1] + ' to ' + level) })
  if (dialog && !name(dialog)) found.add('the form over the page has no name')
  if (!document.querySelector('main')) found.add('no main part')
  return [...found]
})()`

/** The same, in the light and in the dark. */
export async function look(page: { run<T>(script: string): Promise<T>; scheme(value: 'dark' | 'light'): Promise<unknown> }) {
  const light = await page.run<string[]>(AUDIT)
  await page.scheme('dark')
  const dark = await page.run<string[]>(AUDIT)
  await page.scheme('light')
  return [...light, ...dark.filter((found) => !light.includes(found)).map((found) => `in the dark: ${found}`)]
}
