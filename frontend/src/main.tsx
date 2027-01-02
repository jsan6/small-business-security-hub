import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import Site from './components/Site'
import { keepPlace } from './utils/keepPlace'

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
        className="sticky top-0 z-[100] bg-warn-fill px-4 py-1.5 text-center text-sm font-bold tracking-wide text-on-warn print:hidden"
      >
        TEST COPY · fake data only · not your real Security Hub
      </p>
    )}
    <Site />
  </StrictMode>,
)
