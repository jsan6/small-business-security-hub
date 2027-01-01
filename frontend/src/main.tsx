import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import AuthGate, { WholePage } from './components/auth/AuthGate'
import { BAD_DAY_PATH, HELP_PATH } from './services/api'
import { keepPlace } from './utils/keepPlace'
import { BadDayPage, HelpPage } from './utils/parts'

// Set VITE_TEST_COPY=1 when starting a throwaway copy, so it can't be
// mistaken for the real one. Off unless set.
const testCopy = import.meta.env.VITE_TEST_COPY === '1'
if (testCopy) document.title = `TEST COPY · ${document.title}`

keepPlace()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {testCopy && (
      <p
        role="note"
        className="sticky top-0 z-[100] bg-amber-300 px-4 py-1.5 text-center text-sm font-bold tracking-wide text-slate-950 print:hidden"
      >
        TEST COPY · fake data only · not your real Security Hub
      </p>
    )}
    {/* These two are outside AuthGate, so they work without the server or an account. */}
    {window.location.pathname === BAD_DAY_PATH ? <WholePage><BadDayPage /></WholePage>
      : window.location.pathname === HELP_PATH ? <WholePage><HelpPage /></WholePage>
        : <AuthGate />}
  </StrictMode>,
)
