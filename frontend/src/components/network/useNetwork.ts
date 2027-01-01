import { useCallback, useEffect, useRef, useState } from 'react'

import { getNetwork, type NetworkPage } from '../../services/network'
import { useLoading } from '../../utils/useLoading'

const WHILE_BUSY_MS = 3000
const OTHERWISE_MS = 60_000

/** The page's data, kept fresh: every 3 seconds while something is happening, every minute otherwise. */
export function useNetwork() {
  const loading = useLoading('The Network page couldn’t be loaded. Try again.')
  const { attempt, loaded, failed } = loading
  const [{ page, receivedAt }, setFound] = useState<{ page: NetworkPage | null; receivedAt: number }>({ page: null, receivedAt: 0 })
  // Goes up with every change, so an answer that was on its way before it doesn't bring the old page back.
  const changes = useRef(0)
  const queue = useRef<Promise<unknown>>(Promise.resolve())

  const setUp = page !== null && !page.agreed_at
  const scanning = page?.scan?.state === 'waiting' || page?.scan?.state === 'running'
  const quietMac = page !== null && !setUp && !page.macs.some((mac) => mac.device_id === page.device_id && mac.on)
  const checking = page?.devices.some(({ doors }) => doors?.state === 'waiting' || doors?.state === 'running')
  const every = setUp || scanning || checking || quietMac ? WHILE_BUSY_MS : OTHERWISE_MS

  const load = useCallback(() => {
    const before = changes.current
    return getNetwork().then(
      (found) => {
        if (before === changes.current) setFound({ page: found, receivedAt: Date.now() })
        loaded()
      },
      failed,
    )
  }, [loaded, failed])

  useEffect(() => {
    void load()
  }, [load, attempt])

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load()
    }, every)
    const back = () => document.visibilityState === 'visible' && void load()
    document.addEventListener('visibilitychange', back)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', back)
    }
  }, [load, every])

  /** One change at a time, in the order they were clicked. */
  const change = useCallback((work: () => Promise<NetworkPage>) => {
    const next = queue.current.then(work, work).then((found) => {
      changes.current += 1
      setFound({ page: found, receivedAt: Date.now() })
      return found
    })
    changes.current += 1
    queue.current = next.catch(() => undefined)
    return next
  }, [])

  return { page, receivedAt, loading, load, change }
}
