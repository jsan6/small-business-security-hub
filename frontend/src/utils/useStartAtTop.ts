import { useLayoutEffect } from 'react'

/**
 * Start at the top when this first shows, and whenever `page` changes. It's all one
 * web page to the browser, so otherwise the next one opens as far down as the last
 * one was. Runs before anything is drawn, so nothing is seen to jump.
 */
export function useStartAtTop(page: string) {
  useLayoutEffect(() => {
    // In braces: newer browsers return a promise here, and React would take it for a clean-up function.
    window.scrollTo({ top: 0, behavior: 'instant' })
  }, [page])
}
