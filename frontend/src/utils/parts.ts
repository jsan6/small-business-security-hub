// The app in parts: each page's code is its own file, fetched when it's needed,
// so signing in and the Overview don't wait for all the others.
// Put a <Later> around these.

import { createElement, lazy, useState, type ComponentType } from 'react'

/** A component whose code comes later, and `fetch` to get it ahead of time. */
function part<Props extends object>(load: () => Promise<{ default: ComponentType<Props> }>) {
  let here: ComponentType<Props> | undefined
  const fetch = () => load().then((file) => {
    here = file.default
    return file
  })
  const Waits = lazy(fetch) as unknown as ComponentType<Props>
  // Once the code is here it's used directly: lazy() alone would show "Opening…"
  // for an instant, the first time, even then.
  function Part(props: Props) {
    const [Component] = useState(() => here ?? Waits)
    return createElement(Component, props)
  }
  return Object.assign(Part, { fetch })
}

export const App = part(() => import('../App'))
export const PrivacyPage = part(() => import('../components/PrivacyPage'))
export const Welcome = part(() => import('../components/Welcome'))
export const FreeCheck = part(() => import('../components/FreeCheck'))
export const TrustPage = part(() => import('../components/TrustPage'))
export const DemoPage = part(() => import('../demo/DemoPage'))
export const HelpPage = part(() => import('../components/HelpPage'))
export const BadDayPage = part(() => import('../components/badDay/BadDayPage'))

export const Account = part(() => import('../components/Account'))
export const ActivityPage = part<{ twoStep: boolean }>(() => import('../components/SignIns').then((file) => ({ default: file.ActivityPage })))
export const Admin = part(() => import('../components/Admin'))
export const AdminFeedback = part(() => import('../components/AdminFeedback'))
export const BadDayInside = part(() => import('../components/badDay/BadDayInside'))
export const FromSpreadsheet = part(() => import('../components/FromSpreadsheet'))
export const Devices = part(() => import('../components/Devices'))
export const DomainCheck = part(() => import('../components/DomainCheck'))
export const OnlineAccounts = part(() => import('../components/OnlineAccounts'))
export const Guides = part<{ owner: boolean; userId: number }>(() => import('../components/Guides'))
export const Network = part(() => import('../components/Network'))
export const Remediation = part(() => import('../components/Remediation'))
export const Reports = part(() => import('../components/Reports'))
export const RiskRegister = part(() => import('../components/RiskRegister'))
export const SecurityAssessments = part(() => import('../components/SecurityAssessments'))
export const Wrapped = part(() => import('../components/Wrapped'))

// The charts use the biggest library we have.
export const ScoreChart = part(() => import('../components/charts/ScoreChart'))
export const AgingChart = part(() => import('../components/charts/AgingChart'))

/**
 * Fetch the other pages ahead of time, one by one, once the Overview is up. The one for
 * a bad day comes first: it matters most when the connection doesn't work. Opening one
 * is then instant, and still works if the site is updated while this tab is open.
 * A failure is left for when the page is opened: <Later> says so then.
 */
export async function fetchPagesAhead() {
  const pages = [
    BadDayInside, Account, ActivityPage, Admin, AdminFeedback, Devices, DomainCheck, Guides, Network, OnlineAccounts, Remediation,
    Reports, RiskRegister, SecurityAssessments, Wrapped, ScoreChart, FromSpreadsheet,
  ]
  for (const page of pages) await page.fetch().catch(() => {})
}
