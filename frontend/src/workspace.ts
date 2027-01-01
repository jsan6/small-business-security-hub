// Who this copy of Security Hub is for, and the wording that goes with it.
// App provides the value (from GET /workspace); components read it with
// useWorkspace().

import { createContext, useContext } from 'react'

import { CATALOGS, type Catalog, type WorkspaceProfile } from './data/controls'

export type { WorkspaceProfile }

export interface Workspace {
  profile: WorkspaceProfile
  /** Optional display name, e.g. "Rivera household" or "Acme Ltd". */
  name: string | null
}

export interface Wording {
  profileLabel: string
  tagline: string
  defaultName: string
  overviewIntro: string
  assetsIntro: string
  assetsStatDetail: string
  risksIntro: string
  riskTitlePlaceholder: string
  inPlace: string
  notApplicable: string
  selfReported: string
  notChecked: string
  reviewed: string
  customControlPlaceholder: string
  reportForPlaceholder: string
}

export const WORDING: Record<WorkspaceProfile, Wording> = {
  business: {
    profileLabel: 'A business or team',
    tagline: 'Business Security Platform',
    defaultName: 'My Organization',
    overviewIntro: "Monitor your organization's security posture and outstanding risks.",
    assetsIntro: 'Register and manage the devices and technology your organization uses.',
    assetsStatDetail: 'Registered business assets',
    risksIntro: 'Identify, assess, and manage security risks across your organization.',
    riskTitlePlaceholder: 'Example: Employee accounts lack MFA',
    inPlace: 'Fully implemented across the business',
    notApplicable: 'Does not apply to this business',
    selfReported: 'Stated by the business, not verified',
    notChecked: 'No evidence collected yet',
    reviewed: 'Someone has looked at supporting evidence',
    customControlPlaceholder: 'Example: Background checks for finance staff',
    reportForPlaceholder: 'Business name',
  },
  personal: {
    profileLabel: 'Just me, or my household',
    tagline: 'Personal security',
    defaultName: 'Personal',
    overviewIntro: 'Keep track of how well your accounts and devices are protected, and what to do next.',
    assetsIntro: 'Keep a list of your phones, computers, tablets and other devices.',
    assetsStatDetail: 'Devices on your list',
    risksIntro: "Note what could go wrong, how likely it is, and how much it would matter.",
    riskTitlePlaceholder: 'Example: Same password used on several accounts',
    inPlace: 'Done on all my accounts and devices',
    notApplicable: "Doesn't apply to me",
    selfReported: 'Checked by me, not by anyone else',
    notChecked: 'Not checked yet',
    reviewed: 'Someone else has looked too',
    customControlPlaceholder: "Example: The kids' tablets have parental controls",
    reportForPlaceholder: 'Your name or household',
  },
}

export const DEFAULT_WORKSPACE: Workspace = { profile: 'business', name: null }

export const WorkspaceContext = createContext<Workspace>(DEFAULT_WORKSPACE)

/** An office's word or a household's: say('asset', 'device'). */
export type Say = (office: string, home: string) => string

export const sayFor = (profile: WorkspaceProfile): Say => (office, home) => (profile === 'personal' ? home : office)

// Pages keep one name in the code and the API. This is what a household reads instead.
const HOME_PAGE_NAMES: Record<string, string> = {
  'Asset Inventory': 'Things you own',
  Devices: 'Device checks',
  'Security Assessments': 'Checklist',
  'Risk Register': 'Risks',
  Remediation: 'To do',
}

export function pageName(page: string, profile: WorkspaceProfile): string {
  return sayFor(profile)(page, HOME_PAGE_NAMES[page] ?? page)
}

export function useWorkspace(): Workspace & {
  wording: Wording
  catalog: Catalog
  displayName: string
  say: Say
} {
  const workspace = useContext(WorkspaceContext)
  const wording = WORDING[workspace.profile]
  return {
    ...workspace,
    wording,
    catalog: CATALOGS[workspace.profile],
    displayName: workspace.name || wording.defaultName,
    say: sayFor(workspace.profile),
  }
}

export const PROFILE_CHOICES: { value: WorkspaceProfile; title: string; description: string }[] = [
  {
    value: 'personal',
    title: WORDING.personal.profileLabel,
    description: 'A checklist for your own accounts, phones, computers, backups and home Wi-Fi.',
  },
  {
    value: 'business',
    title: WORDING.business.profileLabel,
    description: 'A checklist for staff accounts, company devices, vendors and incident plans.',
  },
]
