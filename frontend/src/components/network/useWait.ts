import { useEffect, useState } from 'react'

import type { NetworkPage } from '../../services/network'

/** Counts up each second while it's needed. */
export function useNow(on: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!on) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [on])
  return now
}

/** Seconds until the next scan may be asked for, counted down from when the page's data came in. */
export function useWait(page: NetworkPage, receivedAt: number) {
  const now = useNow(page.ask_again_in > 0)
  return Math.max(0, page.ask_again_in - Math.max(0, now - receivedAt) / 1000)
}
