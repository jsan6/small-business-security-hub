import { useState } from 'react'

import type { Carried } from '../data/freeCheck'
import { BAD_DAY_PATH, CHECK_PATH, DEMO_PATH, HELP_PATH, TRUST_PATH } from '../services/api'
import { BadDayPage, DemoPage, FreeCheck, HelpPage, TrustPage } from '../utils/parts'
import AuthGate, { WholePage } from './auth/AuthGate'

/** What this address shows. All but the last are outside AuthGate, so they work without an account. */
export default function Site() {
  // Set when someone goes from the free check to a new account. Kept in memory only: no address, no storage.
  const [fromCheck, setFromCheck] = useState<{ carried: Carried | null } | null>(null)
  if (fromCheck) return <AuthGate joining carried={fromCheck.carried} />
  switch (window.location.pathname) {
    case BAD_DAY_PATH:
      return <WholePage><BadDayPage /></WholePage>
    case HELP_PATH:
      return <WholePage><HelpPage /></WholePage>
    case TRUST_PATH:
      return <WholePage><TrustPage /></WholePage>
    case DEMO_PATH:
      return <WholePage><DemoPage /></WholePage>
    case CHECK_PATH:
      return <WholePage><FreeCheck onCreateAccount={(carried) => {
        window.history.pushState(null, '', '/')
        setFromCheck({ carried })
      }} /></WholePage>
    default:
      return <AuthGate />
  }
}
