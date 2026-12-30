// One way for every page to load its data, say so when it can't, and try again.
// Show the problem with <LoadError>, and the data only once `ready` is true:
// zeros or an empty list would look like the data had gone.

import { useCallback, useState } from 'react'

import { apiErrorMessage } from '../services/api'

export interface Loading {
  /** Put this in the loading effect's dependencies: it changes to load again. */
  attempt: number
  /** The data has loaded at least once, so there is something true to show. */
  ready: boolean
  /** A request is on its way. */
  busy: boolean
  /** Why the latest load failed, or '' if it didn't. */
  error: string
  loaded: () => void
  failed: (error: unknown) => void
  /** Load again: for "Try again", a refresh button, or after a change. */
  reload: () => void
}

export function useLoading(fallback: string): Loading {
  const [attempt, setAttempt] = useState(0)
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')

  const loaded = useCallback(() => {
    setReady(true)
    setBusy(false)
    setError('')
  }, [])

  const failed = useCallback((problem: unknown) => {
    setBusy(false)
    setError(apiErrorMessage(problem, fallback))
  }, [fallback])

  // The error stays until the answer is in, so nothing flashes in between.
  const reload = useCallback(() => {
    setBusy(true)
    setAttempt((value) => value + 1)
  }, [])

  return { attempt, ready, busy, error, loaded, failed, reload }
}
