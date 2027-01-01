/**
 * Keeps the place of someone who uses a keyboard or a screen reader.
 *
 * When the button you just pressed goes away (you deleted the risk it belonged to), browsers put the focus
 * nowhere, and a screen reader starts again at the top of the page. This puts it on the nearest heading that's
 * still there. And a button that was only off while something was saved gets its focus back.
 *
 * Nothing moves on the screen, and it never takes the focus from something else.
 */
export function keepPlace(page: Document = document) {
  // What had the focus, and everything around it, from the inside out.
  let trail: Element[] = []
  let wasOff = false
  const nowhere = () => !page.activeElement || page.activeElement === page.body
  const isOff = (one: Element) => one instanceof HTMLButtonElement && one.disabled

  page.addEventListener('focusin', (event) => {
    trail = []
    wasOff = false
    for (let at = event.target as Element | null; at; at = at.parentElement) trail.push(at)
  })
  page.addEventListener('focusout', () => {
    // They clicked beside it: that's a choice, not a loss.
    queueMicrotask(() => {
      if (trail[0]?.isConnected && !wasOff && nowhere()) trail = []
    })
  })

  const look = () => {
    const [last] = trail
    if (!last) return
    if (!nowhere()) {
      if (!isOff(last)) wasOff = false // it's on again, and never lost the focus
      return
    }
    if (last.isConnected) {
      if (wasOff && !isOff(last)) (last as HTMLElement).focus({ preventScroll: true })
      return
    }
    const around = trail.find((one) => one.isConnected)
    trail = []
    for (let at = around ?? null; at; at = at.parentElement) {
      const heading = [...at.querySelectorAll<HTMLElement>('h1, h2, h3, h4')].find((one) => one.checkVisibility())
      if (!heading) continue
      if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
      heading.focus({ preventScroll: true })
      return
    }
  }
  // A moment later: what closes a form or opens another page often chooses a place itself, and that comes first.
  let waiting = 0
  new MutationObserver(() => {
    // At once: saving can be over before the moment is.
    if (trail[0] && isOff(trail[0])) wasOff = true
    window.clearTimeout(waiting)
    waiting = window.setTimeout(look, 50)
  }).observe(page.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] })
}
