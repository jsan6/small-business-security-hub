import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import AuthGate, { WholePage } from './components/auth/AuthGate'
import type { Carried } from './data/freeCheck'
import { BAD_DAY_PATH, CHECK_PATH, HELP_PATH } from './services/api'
import { keepPlace } from './utils/keepPlace'
import { BadDayPage, FreeCheck, HelpPage } from './utils/parts'

// Set VITE_TEST_COPY=1 when starting a throwaway copy, so it can't be
// mistaken for the real one. Off unless set.
const testCopy = import.meta.env.VITE_TEST_COPY === '1'
if (testCopy) document.title = `TEST COPY · ${document.title}`

keepPlace()

/** What this address shows. The first three are outside AuthGate, so they work without the server or an account. */
function Site() {
  // Set when someone goes from the free check to a new account. Kept in memory only: no address, no storage.
  const [fromCheck, setFromCheck] = useState<{ carried: Carried | null } | null>(null)
  if (fromCheck) return <AuthGate joining carried={fromCheck.carried} />
  switch (window.location.pathname) {
    case BAD_DAY_PATH:
      return <WholePage><BadDayPage /></WholePage>
    case HELP_PATH:
      return <WholePage><HelpPage /></WholePage>
    case CHECK_PATH:
      return <WholePage><FreeCheck onCreateAccount={(carried) => {
        window.history.pushState(null, '', '/')
        setFromCheck({ carried })
      }} /></WholePage>
    default:
      return <AuthGate />
  }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {testCopy && (
      <p
        role="note"
        className="sticky top-0 z-[100] bg-warn-fill px-4 py-1.5 text-center text-sm font-bold tracking-wide text-on-warn print:hidden"
      >
        TEST COPY · fake data only · not your real Security Hub
      </p>
    )}
    <Site />
  </StrictMode>,
)
