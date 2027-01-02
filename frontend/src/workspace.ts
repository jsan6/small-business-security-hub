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
  /** Two letters, or null when nobody said (utils/country.ts). */
  country: string | null
  count_pages?: boolean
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
  partly: string
  notInPlace: string
  notAssessed: string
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
    tagline: 'Security for your business',
    defaultName: 'My business',
    overviewIntro: 'How well your accounts and devices are protected, and what to do next.',
    assetsIntro: 'Keep a list of the devices and services your business uses.',
    assetsStatDetail: 'On your list',
    risksIntro: 'Note what could go wrong, how likely it is, and how much it would matter.',
    riskTitlePlaceholder: 'Example: Work email has no two-step sign-in',
    inPlace: 'Done for everyone in the business',
    partly: 'Done for some, but not for all',
    notInPlace: 'Not done yet',
    notAssessed: 'Nobody has looked at this yet',
    notApplicable: 'Doesn’t apply to this business',
    selfReported: 'Checked by us, not by anyone else',
    notChecked: 'Not checked yet',
    reviewed: 'Someone else has looked too',
    customControlPlaceholder: 'Example: Background checks for finance staff',
    reportForPlaceholder: 'Business name',
  },
  personal: {
    profileLabel: 'Just me, or my household',
    tagline: 'Personal security',
    defaultName: 'Personal',
    overviewIntro: 'How well your accounts and devices are protected, and what to do next.',
    assetsIntro: 'Keep a list of your phones, computers, tablets and other devices.',
    assetsStatDetail: 'On your list',
    risksIntro: 'Note what could go wrong, how likely it is, and how much it would matter.',
    riskTitlePlaceholder: 'Example: Same password used on several accounts',
    inPlace: 'Done on all my accounts and devices',
    partly: 'Done for some, but not for all',
    notInPlace: 'Not done yet',
    notAssessed: 'I haven’t looked at this yet',
    notApplicable: 'Doesn’t apply to me',
    selfReported: 'Checked by me, not by anyone else',
    notChecked: 'Not checked yet',
    reviewed: 'Someone else has looked too',
    customControlPlaceholder: 'Example: The kids’ tablets have parental controls',
    reportForPlaceholder: 'Your name or household',
  },
}

export const DEFAULT_WORKSPACE: Workspace = { profile: 'business', name: null, country: null }

export const WorkspaceContext = createContext<Workspace>(DEFAULT_WORKSPACE)

/** False for someone who can only look: the buttons that change something aren't shown. The server refuses them anyway. */
export const CanChange = createContext(true)

/** In a sentence: "You're a member." */
export const A_ROLE = { owner: 'an owner', member: 'a member', viewer: 'a viewer' } as const
export const ROLE_NAMES = { owner: 'Owner', member: 'Member', viewer: 'Viewer' } as const

/** An office's word or a household's: 'device'. */
export type Say = (office: string, home: string) => string

export const sayFor = (profile: WorkspaceProfile): Say => (office, home) => (profile === 'personal' ? home : office)

export function useWorkspace(): Workspace & {
  wording: Wording
  catalog: Catalog
  displayName: string
  say: Say
  canChange: boolean
} {
  const workspace = useContext(WorkspaceContext)
  const canChange = useContext(CanChange)
  const wording = WORDING[workspace.profile]
  return {
    ...workspace,
    wording,
    catalog: CATALOGS[workspace.profile],
    displayName: workspace.name || wording.defaultName,
    say: sayFor(workspace.profile),
    canChange,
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
    description: 'A checklist for staff accounts, work devices, suppliers and what to do when something goes wrong.',
  },
]
