
import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  Building2,
  CircleHelp,
  FileSpreadsheet,
  FileText,
  Gauge,
  Globe,
  History,
  Home,
  KeyRound,
  Laptop,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Menu,
  MessageSquare,
  Monitor,
  Network as NetworkIcon,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  UserCog,
  X,
} from 'lucide-react'

import {
  getAllAssets,
  getDashboard,
  getDomains,
  createAsset,
  updateAsset,
  deleteAsset,
  getWorkspace,
  logout,
  type Asset,
  type AssetPayload,
  type DashboardData,
  type User,
  HELP_PATH,
  PRIVACY_PATH,
  requestErrorMessage,
  type ReminderPage,
} from './services/api'
import type { Answers } from './data/badDay'
import SendFeedback from './components/SendFeedback'
import Modal from './components/Modal'
import { useSideMenu } from './utils/useSideMenu'
import { BackupReminder } from './components/Backups'
import PasswordBreachBanner from './components/PasswordBreachBanner'
import CheckedDevices from './components/CheckedDevices'
import OverviewInsights from './components/OverviewInsights'
import ReminderBell from './components/ReminderBell'
import { DEFAULT_WORKSPACE, WORDING, WorkspaceContext, pageName, sayFor, useWorkspace, type Say, type Workspace } from './workspace'
import Later from './components/Later'
import LoadError from './components/LoadError'
import {
  Account, ActivityPage, Admin, AdminFeedback, BadDayInside, Devices, DomainCheck, FromSpreadsheet, Guides, Network, OnlineAccounts, Remediation, Reports, RiskRegister,
  SecurityAssessments, Wrapped,
} from './utils/parts'
import SetupGuide from './components/SetupGuide'
import { guideForAsset } from './data/setupGuides'
import { HELP_FOR } from './utils/help'
import { useLoading } from './utils/useLoading'
import type { DeviceStart } from './utils/thisDevice'
import { useStartAtTop } from './utils/useStartAtTop'

/** The menu, in this order. Overview is first, and in no group: it's about all of them. */
const MENU_GROUPS = ['What you have', 'What to do', 'Your workspace', 'Server'] as const

const navigation: { label: string; icon: typeof LayoutDashboard; group?: typeof MENU_GROUPS[number]; ownerOnly?: boolean; adminOnly?: boolean }[] = [
  { label: 'Overview', icon: LayoutDashboard },
  { label: 'Network', icon: NetworkIcon, group: 'What you have', ownerOnly: true },
  { label: 'Asset Inventory', icon: Monitor, group: 'What you have' },
  { label: 'Online accounts', icon: KeyRound, group: 'What you have' },
  { label: 'Devices', icon: Laptop, group: 'What you have' },
  { label: 'Domain check', icon: Globe, group: 'What you have' },
  { label: 'Security Assessments', icon: ShieldCheck, group: 'What to do' },
  { label: 'Risk Register', icon: AlertTriangle, group: 'What to do' },
  { label: 'Remediation', icon: Activity, group: 'What to do' },
  { label: 'Guides', icon: BookOpen, group: 'What to do' },
  { label: 'Reports', icon: FileText, group: 'Your workspace' },
  { label: 'Audit Log', icon: History, group: 'Your workspace', ownerOnly: true },
  { label: 'Account', icon: UserCog, group: 'Your workspace' },
  // The server's admin only (granted with python -m app.manage make-admin):
  // totals across workspaces, not part of this one.
  { label: 'Admin', icon: Gauge, group: 'Server', adminOnly: true },
  { label: 'Feedback', icon: MessageSquare, group: 'Server', adminOnly: true },
]

/** Not in the menu's list: always at the bottom of it instead. */
const BAD_DAY = 'I think I got hacked'
/** Already filled in after "Was this you?" about a Security Hub sign-in. */
const NOT_ME: Answers = { happened: ['signin'], accounts: ['hub'] }

const LOAD_FAILED = 'Your data couldn’t be loaded. Try again.'

const emptyForm: AssetPayload = {
  name: '',
  asset_type: 'Laptop',
  manufacturer: '',
  model: '',
  operating_system: '',
  os_version: '',
  owner: '',
  criticality: 'medium',
  status: 'active',
  notes: '',
}

/** These pages have their own big heading, so the bar above isn't a second one. */
const OWN_HEADING = new Set([
  'Overview', 'Asset Inventory', 'Security Assessments', 'Risk Register', 'Remediation', 'Reports', 'Account', 'Admin', 'Feedback',
  'I think I got hacked', 'Network', 'Online accounts', 'Guides',
])

function hasMoreDetails(asset: Asset | null) {
  return Boolean(asset && (asset.manufacturer || asset.model || asset.operating_system || asset.os_version || asset.owner))
}

function assetStatuses(say: Say): { value: AssetPayload['status']; label: string }[] {
  return [
    { value: 'active', label: say('Active', 'In use') },
    { value: 'inactive', label: say('Inactive', 'Not in use') },
    { value: 'maintenance', label: say('Maintenance', 'Being repaired') },
    { value: 'retired', label: say('Retired', 'No longer have it') },
    { value: 'lost', label: 'Lost' },
  ]
}

function CriticalityBadge({ value }: { value: string }) {
  const styles: Record<string, string> = {
    high: 'bg-red-500/10 text-red-400',
    medium: 'bg-amber-500/10 text-amber-400',
    low: 'bg-emerald-500/10 text-emerald-400',
  }

  return (
    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${styles[value] ?? 'bg-slate-700 text-slate-300'}`}>
      {value.charAt(0).toUpperCase() + value.slice(1)}
    </span>
  )
}

function StatusBadge({ value }: { value: string }) {
  const { say } = useWorkspace()
  const styles: Record<string, string> = {
    active: 'bg-emerald-500/10 text-emerald-400',
    inactive: 'bg-slate-700 text-slate-300',
    maintenance: 'bg-amber-500/10 text-amber-400',
    retired: 'bg-slate-700 text-slate-400',
    lost: 'bg-red-500/10 text-red-400',
  }

  return (
    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${styles[value] ?? 'bg-slate-700 text-slate-300'}`}>
      {assetStatuses(say).find((one) => one.value === value)?.label ?? value}
    </span>
  )
}

/** How many of the newest assets the Overview shows. */
const RECENT_ASSETS = 5

interface AssetTableProps {
  assets: Asset[]
  onEdit: (asset: Asset) => void
  onDelete: (asset: Asset) => void
  /** With nothing on the list yet: opens the form to add the first one. */
  onAddFirst?: () => void
}

function AssetTable({ assets, onEdit, onDelete, onAddFirst }: AssetTableProps) {
  const { say } = useWorkspace()
  return (
    <div className="@container relative overflow-x-auto">
      <table className="@max-2xl:stacked-table w-full text-left text-sm">
        <thead className="bg-slate-900/60 text-xs text-slate-400">
          <tr>
            <th className="px-5 py-4 font-medium">{say('Asset', 'Name')}</th>
            <th className="px-5 py-4 font-medium">Type</th>
            <th className="px-5 py-4 font-medium">Manufacturer / Model</th>
            <th className="px-5 py-4 font-medium">{say('Criticality', 'Importance')}</th>
            <th className="px-5 py-4 font-medium">Status</th>
            <th className="px-5 py-4 text-right font-medium">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {assets.map((asset) => (
            <tr key={asset.id} className="transition hover:bg-slate-800/30">
              <td className="px-5 py-4">
                <div className="flex items-center gap-3">
                  <div className="rounded-lg bg-slate-800 p-2 text-slate-400">
                    <Monitor size={17} />
                  </div>
                  <div>
                    <p className="font-medium text-slate-200">{asset.name}</p>
                    <p className="text-xs text-slate-400">
                      {asset.owner || 'No assigned owner'}
                    </p>
                  </div>
                </div>
              </td>
              <td data-label="Type" className="px-5 py-4 text-slate-400">{asset.asset_type}</td>
              <td data-label="Manufacturer / Model" className="px-5 py-4 text-slate-400">
                {asset.manufacturer || '—'}
                {asset.model ? ` / ${asset.model}` : ''}
              </td>
              <td data-label={say('Criticality', 'Importance')} className="px-5 py-4">
                <CriticalityBadge value={asset.criticality} />
              </td>
              <td data-label="Status" className="px-5 py-4">
                <StatusBadge value={asset.status} />
              </td>
              <td className="px-5 py-4">
                <div className="flex justify-end gap-2">
                  <button
                    onClick={() => onEdit(asset)}
                    title={say('Edit asset', 'Edit')}
                    aria-label={`Edit ${asset.name}`}
                    className="rounded-lg border border-slate-700 p-2 text-slate-400 hover:border-cyan-500/50 hover:text-cyan-400"
                  >
                    <Pencil size={15} />
                  </button>
                  <button
                    onClick={() => onDelete(asset)}
                    title={say('Delete asset', 'Delete')}
                    aria-label={`Delete ${asset.name}`}
                    className="rounded-lg border border-slate-700 p-2 text-slate-400 hover:border-red-500/50 hover:text-red-400"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </td>
            </tr>
          ))}

          {assets.length === 0 && (
            <tr>
              <td colSpan={6} className="px-5 py-12 text-center text-slate-400">
                {onAddFirst ? (
                  <>
                    Nothing here yet.{' '}
                    <button type="button" onClick={onAddFirst} className="font-semibold text-cyan-300 hover:underline">
                      Add your first device
                    </button>
                  </>
                ) : (
                  'Nothing matches your search or filters.'
                )}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  const letters = parts.length > 1 ? [parts[0][0], parts[parts.length - 1][0]] : [parts[0]?.[0] ?? '?']
  return letters.join('').toUpperCase()
}

/**
 * Goes to a heading and focuses it. Put it after the page, inside the same <Later>, so both appear together.
 * The sections above it are still loading and growing, so it stays at the heading until they've
 * had time to, or until the person does something.
 */
function Arrive({ at, onArrived }: { at: string; onArrived: (next: '') => void }) {
  useEffect(() => {
    let heading: HTMLElement | null = null
    const go = () => {
      if (!heading) { // Not there yet? Some sections only show once they've loaded.
        heading = document.getElementById(at)
        heading?.focus({ preventScroll: true })
      }
      heading?.scrollIntoView({ block: 'start', behavior: 'instant' })
    }
    go()

    const arrived = () => onArrived('')
    const growing = new ResizeObserver(go)
    growing.observe(document.body)
    const timer = window.setTimeout(arrived, 3000)
    const actions = ['wheel', 'touchstart', 'pointerdown', 'keydown']
    for (const action of actions) window.addEventListener(action, arrived)
    return () => {
      growing.disconnect()
      window.clearTimeout(timer)
      for (const action of actions) window.removeEventListener(action, arrived)
      arrived() // Leaving the page counts too: opening it again from the menu starts at its top.
    }
  }, [at, onArrived])
  return null
}

interface AppProps {
  user: User
  onUserChange: (user: User) => void
  onSignedOut: () => void
}

function App({ user, onUserChange, onSignedOut }: AppProps) {
  const mainRef = useRef<HTMLElement>(null)
  const { open: mobileMenuOpen, setOpen: setMobileMenuOpen, closeButton: closeMenuButton, away: menuAway } = useSideMenu()
  const [dashboard, setDashboard] = useState<DashboardData | null>(null)
  const [assets, setAssets] = useState<Asset[]>([])
  const [activePage, setPage] = useState('Overview')
  // `opened` counts up, so choosing it again from an alert starts from that alert.
  const [badDay, setBadDay] = useState<{ opened: number; startWith?: Answers }>({ opened: 0 })
  // Null until it has loaded: the wrong wording or checklist would be worse than waiting.
  const [savedWorkspace, setWorkspace] = useState<Workspace | null>(null)
  const workspace = savedWorkspace ?? DEFAULT_WORKSPACE
  const workspaceLoading = useLoading('Your workspace couldn’t be loaded. Try again.')
  const { attempt: workspaceAttempt, loaded: workspaceLoaded, failed: workspaceFailed } = workspaceLoading
  const wording = WORDING[workspace.profile]
  const say = sayFor(workspace.profile)
  const PageTitle = OWN_HEADING.has(activePage) ? 'p' : 'h1'
  useEffect(() => {
    const copy = import.meta.env.VITE_TEST_COPY === '1' ? 'TEST COPY · ' : ''
    document.title = `${copy}${pageName(activePage, workspace.profile)} · Security Hub`
  }, [activePage, workspace.profile])
  const workspaceName = workspace.name || wording.defaultName

  // Who this copy is for: picks the checklist and wording everywhere.
  useEffect(() => {
    let ignore = false
    getWorkspace()
      .then((settings) => {
        if (ignore) return
        setWorkspace(settings)
        workspaceLoaded()
      })
      .catch((err) => {
        if (!ignore) workspaceFailed(err)
      })
    return () => {
      ignore = true
    }
  }, [workspaceAttempt, workspaceLoaded, workspaceFailed])
  // Few households have a domain, so there it's only in the menu once they do.
  // If that can't be checked, it shows, rather than hide something they use.
  const [hasDomains, setHasDomains] = useState(false)
  const personal = savedWorkspace?.profile === 'personal'
  useEffect(() => {
    if (!personal) return
    let ignore = false
    getDomains()
      .then((domains) => !ignore && setHasDomains(domains.length > 0))
      .catch(() => !ignore && setHasDomains(true))
    return () => {
      ignore = true
    }
  }, [personal, activePage])
  // Not before it's known which this is, or it would appear, vanish and come back.
  const showDomains = activePage === 'Domain check' || Boolean(workspaceLoading.error) || (savedWorkspace !== null && (!personal || hasDomains))
  const inMenu = navigation.filter((item) => (!item.adminOnly || user.is_admin) && (!item.ownerOnly || user.role === 'owner')
    && (item.label !== 'Domain check' || showDomains))

  // Bumped by the refresh button so the Overview's score and next steps reload too.
  const [refreshKey, setRefreshKey] = useState(0)
  // Security Wrapped, a month in review, opens over any page.
  const [wrappedOpen, setWrappedOpen] = useState(false)
  const [spreadsheetOpen, setSpreadsheetOpen] = useState(false)

  // "Just bought something": what was added a moment ago, and the steps when they're open.
  const [justAdded, setJustAdded] = useState<{ name: string; guide: string } | null>(null)
  const [settingUp, setSettingUp] = useState<{ name?: string; guide: string | null } | null>(null)

  useStartAtTop(activePage)

  // Open the Account page at one of its sections (<Arrive> goes there once the page is up).
  const [accountSection, setAccountSection] = useState('')
  function openAccountSection(headingId: string) {
    setActivePage('Account')
    setAccountSection(headingId)
  }

  function openBadDay(startWith?: Answers) {
    setBadDay((current) => ({ opened: current.opened + 1, startWith }))
    setActivePage(BAD_DAY)
  }

  function openPasswordForm() {
    openAccountSection('password-heading')
  }

  function openBackups() {
    openAccountSection('backups-heading')
  }

  /** For the bell and the next step. Some go straight to their section of the Account page; Wrapped opens over the page. */
  /** "Check this iPhone" on the Overview: the Devices page starts with that. Any other way there starts nothing. */
  const [deviceStart, setDeviceStart] = useState<DeviceStart | null>(null)

  function openFromReminder(page: ReminderPage) {
    if (page === 'Account') openBackups()
    else if (page === 'Two-step sign-in') openAccountSection('two-step-heading')
    else if (page === 'Family helper') openAccountSection('helpers-heading')
    else if (page === 'Your email address') openAccountSection('email-address-heading')
    else if (page === 'Change password') openPasswordForm()
    else if (page === 'Wrapped') setWrappedOpen(true)
    else setActivePage(page)
  }
  const loading = useLoading(LOAD_FAILED)
  const { attempt, loaded, failed } = loading

  function setActivePage(page: string) {
    // Its numbers may have changed on the page someone comes from.
    if (page === 'Overview' && activePage !== 'Overview') loading.reload()
    setPage(page)
    setDeviceStart(null)
  }

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const [search, setSearch] = useState('')
  const [criticalityFilter, setCriticalityFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')

  const [modalOpen, setModalOpen] = useState(false)
  const [editingAsset, setEditingAsset] = useState<Asset | null>(null)
  const [formData, setFormData] = useState<AssetPayload>(emptyForm)
  // For whoever opened the form from another page: told the new asset's number once it's saved.
  const afterCreate = useRef<((assetId: number) => Promise<void>) | undefined>(undefined)

  function loadData() {
    setRefreshKey((value) => value + 1)
    loading.reload()
  }

  useEffect(() => {
    let ignore = false

    Promise.all([getDashboard(), getAllAssets()])
      .then(([dashboardData, assetData]) => {
        if (ignore) return
        setDashboard(dashboardData)
        setAssets(assetData)
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  async function handleSignOut() {
    try {
      await logout()
    } catch {
      // Even if the request fails, leave the app; the session cookie is
      // HttpOnly and expires on its own.
    }
    onSignedOut()
  }

  function openAssetForm(fill?: Partial<AssetPayload>, saved?: (assetId: number) => Promise<void>) {
    afterCreate.current = saved
    setEditingAsset(null)
    setFormData({ ...emptyForm, ...fill })
    setError('')
    setSuccess('')
    setModalOpen(true)
  }

  const openNewAsset = () => openAssetForm()

  function openEditAsset(asset: Asset) {
    setEditingAsset(asset)
    setFormData({
      name: asset.name,
      asset_type: asset.asset_type,
      manufacturer: asset.manufacturer ?? '',
      model: asset.model ?? '',
      operating_system: asset.operating_system ?? '',
      os_version: asset.os_version ?? '',
      owner: asset.owner ?? '',
      criticality: asset.criticality,
      status: asset.status as AssetPayload['status'],
      notes: asset.notes ?? '',
    })
    setError('')
    setSuccess('')
    setModalOpen(true)
  }

  function closeModal() {
    if (saving) return
    setModalOpen(false)
    setEditingAsset(null)
  }

  async function handleSave(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setSuccess('')
    setJustAdded(null)

    try {
      const payload: AssetPayload = {
        ...formData,
        name: formData.name.trim(),
        asset_type: formData.asset_type.trim(),
        manufacturer: formData.manufacturer?.trim() || null,
        model: formData.model?.trim() || null,
        operating_system: formData.operating_system?.trim() || null,
        os_version: formData.os_version?.trim() || null,
        owner: formData.owner?.trim() || null,
        notes: formData.notes?.trim() || null,
      }

      if (editingAsset) {
        await updateAsset(editingAsset.id, payload)
        setSuccess(say('Asset updated successfully.', 'Saved.'))
      } else {
        const created = await createAsset(payload)
        // Another page that opened the form says so itself, once it has linked the two.
        if (afterCreate.current) await afterCreate.current(created.id)
        else {
          const guide = guideForAsset(payload.name, payload.asset_type)
          setJustAdded(guide ? { name: payload.name, guide } : null)
          setSuccess(say('Asset created successfully.', 'Added to your list.'))
        }
      }

      setModalOpen(false)
      setEditingAsset(null)
      loadData()
    } catch (err) {
      setError(requestErrorMessage(err, say('Unable to save the asset. Check the information and try again.', 'Unable to save it. Check the information and try again.')))
    } finally {
      setSaving(false)
    }
  }

  async function handleDelete(asset: Asset) {
    const confirmed = window.confirm(
      `Are you sure you want to delete "${asset.name}"? This cannot be undone.`
    )

    if (!confirmed) return

    try {
      setError('')
      setSuccess('')
      await deleteAsset(asset.id)
      setJustAdded(null)
      setSuccess(`${asset.name} was deleted.`)
      loadData()
    } catch (err) {
      setError(requestErrorMessage(err, say('Unable to delete this asset. Please try again.', 'Unable to delete it. Please try again.')))
    }
  }

  const filteredAssets = assets.filter((asset) => {
    const searchText = search.toLowerCase()

    const matchesSearch =
      asset.name.toLowerCase().includes(searchText) ||
      asset.asset_type.toLowerCase().includes(searchText) ||
      (asset.manufacturer ?? '').toLowerCase().includes(searchText) ||
      (asset.model ?? '').toLowerCase().includes(searchText) ||
      (asset.owner ?? '').toLowerCase().includes(searchText)

    const matchesCriticality =
      criticalityFilter === 'all' ||
      asset.criticality === criticalityFilter

    const matchesStatus =
      statusFilter === 'all' || asset.status === statusFilter

    return matchesSearch && matchesCriticality && matchesStatus
  })

  /** Nothing has been added or answered yet. */
  const empty = loading.ready && !dashboard?.assets_tracked && !dashboard?.controls_assessed && !dashboard?.open_risks
  const stats = [
    {
      label: say('Assets Tracked', 'Things you own'),
      value: dashboard?.assets_tracked ?? '—',
      icon: Monitor,
      detail: wording.assetsStatDetail,
    },
    {
      label: say('High Criticality', 'Matter most'),
      value: dashboard?.high_criticality_assets ?? '—',
      icon: ShieldAlert,
      detail: say('Assets requiring attention', 'Look after these first'),
    },
    {
      label: say('Controls Assessed', 'Checklist'),
      value: dashboard?.controls_assessed ?? '—',
      icon: ShieldCheck,
      detail: say('Security controls reviewed', 'Questions answered'),
    },
    {
      label: 'Open Risks',
      value: dashboard?.open_risks ?? '—',
      icon: AlertTriangle,
      detail: 'Risks awaiting resolution',
    },
  ]

  return (
    <WorkspaceContext.Provider value={workspace}>
    <div className="min-h-screen bg-[#080d18] text-slate-200 print:min-h-0 print:bg-white">
      <a
        href="#main"
        onClick={(event) => {
          event.preventDefault()
          mainRef.current?.focus()
        }}
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[70] focus:rounded-lg focus:bg-cyan-400 focus:px-4 focus:py-3 focus:font-semibold focus:text-slate-950"
      >
        Skip to the page
      </a>
      <div className="flex min-h-screen print:block print:min-h-0">

        {/* Sidebar */}
        <aside
          className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-slate-800 bg-[#0b1220] transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0 print:hidden ${
            mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
          inert={menuAway}
        >
          <div className="flex h-20 shrink-0 items-center gap-3 border-b border-slate-800 px-6">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400">
              <Shield size={23} />
            </div>
            <div>
              <p className="text-sm font-bold tracking-wide text-white">SECURITY HUB</p>
              <p className="text-xs text-slate-400">{savedWorkspace && wording.tagline}</p>
            </div>
            <button
              type="button"
              ref={closeMenuButton}
              onClick={() => setMobileMenuOpen(false)}
              aria-label="Close menu"
              className="-m-2 ml-auto p-2 text-slate-400 lg:hidden"
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>

          <div className="min-h-0 overflow-y-auto overscroll-contain px-4 py-6">
            <nav aria-label="Menu" className="space-y-5">
              {[undefined, ...MENU_GROUPS]
                .map((group) => ({ group, items: inMenu.filter((item) => item.group === group) }))
                .filter(({ items }) => items.length > 0)
                .map(({ group, items }) => {
                  const id = group && `menu-${group.toLowerCase().replaceAll(' ', '-')}`
                  return (
                    <div key={group ?? 'first'} role={group && 'group'} aria-labelledby={id}>
                      {group && (
                        <p id={id} className="mb-1 px-3 text-xs font-bold uppercase tracking-[0.14em] text-slate-400">{group}</p>
                      )}
                      <div className="space-y-1">
                        {items.map((item) => {
                          const Icon = item.icon
                          const active = activePage === item.label

                          return (
                            <button
                              key={item.label}
                              aria-current={active ? 'page' : undefined}
                              onClick={() => {
                                setActivePage(item.label)
                                setMobileMenuOpen(false)
                              }}
                              className={`flex w-full items-center gap-3 rounded-lg px-3 py-3 text-left text-sm transition ${
                                active
                                  ? 'bg-cyan-500/10 font-semibold text-cyan-400'
                                  : 'text-slate-400 hover:bg-slate-800/70 hover:text-white'
                              }`}
                            >
                              <Icon size={18} aria-hidden="true" />
                              {pageName(item.label, workspace.profile)}
                              {active && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-cyan-400" />}
                            </button>
                          )
                        })}
                      </div>
                    </div>
                  )
                })}
            </nav>
          </div>

          {/* Always in sight, however long the page or the list above. */}
          <div className="mt-auto shrink-0 border-t border-slate-800 p-4">
            <button
              type="button"
              aria-current={activePage === BAD_DAY ? 'page' : undefined}
              onClick={() => {
                openBadDay()
                setMobileMenuOpen(false)
              }}
              className="mb-4 flex min-h-11 w-full items-center gap-3 rounded-lg border border-slate-600 px-3 py-3 text-left text-sm font-medium text-slate-100 hover:bg-slate-800"
            >
              <LifeBuoy size={18} aria-hidden="true" />
              {BAD_DAY}
            </button>
            <a
              href={`${HELP_PATH}#${HELP_FOR[activePage] ?? 'start'}`}
              target="_blank"
              rel="noopener"
              className="flex min-h-11 items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-slate-400 hover:bg-slate-800/70 hover:text-white"
            >
              <CircleHelp size={18} aria-hidden="true" />
              Help with this page<span className="sr-only"> (opens a new tab)</span>
            </a>
            <div className="mt-3 flex items-center gap-3 px-2">
              <div
                aria-hidden="true"
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-700 text-sm font-bold text-white"
              >
                {initials(user.name)}
              </div>
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-white">{user.name}</p>
                <p className="text-xs text-slate-400">
                  {user.role === 'owner' ? 'Owner' : 'Member'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => void handleSignOut()}
                title="Sign out"
                aria-label="Sign out"
                className="ml-auto rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <LogOut size={17} aria-hidden="true" />
              </button>
            </div>
          </div>
        </aside>

        {/* Main content */}
        <main id="main" ref={mainRef} tabIndex={-1} className="min-w-0 flex-1 outline-none">
          <header className="sticky top-0 z-30 flex h-20 items-center justify-between border-b border-slate-800 bg-[#080d18]/95 px-5 backdrop-blur md:px-8 print:hidden">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                aria-label="Open menu"
                className="-m-2 p-2 text-slate-400 lg:hidden"
              >
                <Menu size={22} aria-hidden="true" />
              </button>
              <div>
                {/* A phone has no room for both, and the title says it. */}
                <p className="hidden text-xs text-slate-400 sm:block">{activePage === 'Admin' || activePage === 'Feedback' ? 'Server' : 'Workspace'} / {pageName(activePage, workspace.profile)}</p>
                <PageTitle className="text-lg font-semibold text-white">{pageName(activePage, workspace.profile)}</PageTitle>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <SendFeedback page={activePage} />
              <button
                onClick={loadData}
                className="flex size-11 items-center justify-center rounded-lg border border-slate-700 lg:size-9 text-slate-400 hover:bg-slate-800 hover:text-white"
                title="Refresh data"
                aria-label="Refresh data"
              >
                <RefreshCw size={17} />
              </button>
              <ReminderBell
                refreshKey={refreshKey}
                onNavigate={openFromReminder}
                onHacked={() => openBadDay(NOT_ME)}
              />
              {savedWorkspace && <div className="hidden items-center gap-2 sm:flex">
                {workspace.profile === 'personal' ? (
                  <Home size={17} className="text-slate-400" aria-hidden="true" />
                ) : (
                  <Building2 size={17} className="text-slate-400" aria-hidden="true" />
                )}
                <span className="text-sm text-slate-300">{workspaceName}</span>
              </div>}
            </div>
          </header>

          <div className="mx-auto max-w-[1500px] space-y-7 p-5 md:p-8 print:max-w-none print:p-0">

            <PasswordBreachBanner user={user} onChangePassword={openPasswordForm} />

            {error && !modalOpen && (
              <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300">
                {error}
              </div>
            )}

            {success && (
              <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-300">
                {success}
                {justAdded && (
                  <button type="button" onClick={() => setSettingUp(justAdded)} className="ml-3 font-medium underline">Is it new? Set it up safely</button>
                )}
                <button onClick={() => { setSuccess(''); setJustAdded(null) }} className="ml-3 underline">
                  Dismiss
                </button>
              </div>
            )}

            {!savedWorkspace && (
              workspaceLoading.error
                ? <LoadError loading={workspaceLoading} />
                : <p role="status" className="py-16 text-center text-sm text-slate-400">Loading…</p>
            )}

            {/* The pages: only once we know who this is for, since that picks the checklist and wording. */}
            {savedWorkspace && (
              // A new one for each page, so a page that couldn't be opened doesn't block the others.
              <Later key={activePage}>
            {/* Overview page */}
            {activePage === 'Overview' && (
              <>
                {/* On a phone the menu is hidden, and this shouldn't take two taps. */}
                <button
                  type="button"
                  onClick={() => openBadDay()}
                  className="flex min-h-11 w-full items-center gap-3 rounded-lg border border-slate-600 px-4 py-3 text-left text-sm font-medium text-slate-100 lg:hidden"
                >
                  <LifeBuoy size={18} aria-hidden="true" />
                  {BAD_DAY}
                </button>
                <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                  <div>
                    <h1 className="text-2xl font-bold tracking-tight text-white md:text-3xl">
                      Security Overview
                    </h1>
                    <p className="mt-2 text-sm text-slate-400">
                      {wording.overviewIntro}
                    </p>
                  </div>
                  {loading.ready && (
                    <button
                      onClick={() => {
                        setActivePage('Asset Inventory')
                        openNewAsset()
                      }}
                      className="flex items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-3 text-sm font-semibold text-slate-950 hover:bg-cyan-400"
                    >
                      <Plus size={17} /> {say('Add Asset', 'Add something')}
                    </button>
                  )}
                </section>

                <LoadError loading={loading} onRetry={loadData} />
                {!loading.ready && !loading.error && (
                  <p role="status" className="py-16 text-center text-sm text-slate-400">Loading security dashboard…</p>
                )}

                {/* Nothing below shows until it has loaded: zeros would look like the data had gone. */}
                {loading.ready && (
                <>
                <OverviewInsights
                  refreshKey={refreshKey}
                  onNavigate={setActivePage}
                  user={user}
                  onChanged={loadData}
                  onOpenWrapped={() => setWrappedOpen(true)}
                  onOpenStep={openFromReminder}
                  onCheck={(start) => {
                    setActivePage('Devices')
                    setDeviceStart(start)
                  }}
                  onHacked={() => openBadDay(NOT_ME)}
                >
                {!empty && user.role === 'owner' && !user.server_hosted && <BackupReminder onOpenBackups={openBackups} />}

                {/* All zeros at first, so they'd only make a new person scroll. */}
                {!empty && (
                <>
                <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                  {stats.map((stat) => {
                    const Icon = stat.icon
                    return (
                      <div key={stat.label} className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
                        <div className="flex items-center justify-between">
                          <p className="text-sm text-slate-400">{stat.label}</p>
                          <div className="rounded-lg bg-cyan-500/10 p-2 text-cyan-400">
                            <Icon size={19} />
                          </div>
                        </div>
                        <p className="mt-5 text-3xl font-bold text-white">{stat.value}</p>
                        <p className="mt-2 text-xs text-slate-400">{stat.detail}</p>
                      </div>
                    )
                  })}
                </section>

                <section className="grid grid-cols-1 gap-5 xl:grid-cols-3">
                  <div className="rounded-xl border border-slate-800 bg-[#0d1524] xl:col-span-2">
                    <div className="flex items-center justify-between border-b border-slate-800 p-5">
                      <div>
                        <h2 className="font-semibold text-white">{say('Asset Inventory', 'Things you own')}</h2>
                        <p className="mt-1 text-xs text-slate-400">{say('Recently registered assets', 'Added most recently')}</p>
                      </div>
                      <button
                        onClick={() => setActivePage('Asset Inventory')}
                        className="flex items-center gap-1 text-xs text-cyan-400"
                      >
                        {say('View inventory', 'See the whole list')} <ArrowUpRight size={14} />
                      </button>
                    </div>
                    <AssetTable
                      assets={assets.slice(-RECENT_ASSETS).reverse()}
                      onEdit={openEditAsset}
                      onDelete={(asset) => void handleDelete(asset)}
                      onAddFirst={assets.length ? undefined : () => {
                        setActivePage('Asset Inventory')
                        openNewAsset()
                      }}
                    />
                  </div>

                  <div className="space-y-5">
                    <div className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
                      <div className="flex items-center gap-2">
                        <ShieldCheck size={18} className="text-cyan-400" />
                        <h2 className="font-semibold text-white">{say('Assessment Status', 'Your checklist')}</h2>
                      </div>
                      <p className="mt-5 text-3xl font-bold text-white">
                        {dashboard?.controls_assessed ?? '—'}
                      </p>
                      <p className="mt-1 text-xs text-slate-400">{say('Controls assessed', 'Questions answered')}</p>
                      <p className="mt-4 text-xs text-slate-400">
                        Needing attention: {dashboard?.controls_needing_attention ?? '—'}
                      </p>
                    </div>

                    <div className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
                      <div className="flex items-center gap-2">
                        <AlertTriangle size={18} className="text-amber-400" />
                        <h2 className="font-semibold text-white">Risk Monitoring</h2>
                      </div>
                      <p className="mt-5 text-3xl font-bold text-white">
                        {dashboard?.open_risks ?? '—'}
                      </p>
                      <p className="mt-1 text-xs text-slate-400">Open security risks</p>
                    </div>
                  </div>
                </section>
                </>
                )}
                </OverviewInsights>
                </>
                )}
              </>
            )}

            {/* Asset inventory page */}
            {activePage === 'Asset Inventory' && (
              <>
                <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                  <div>
                    <h1 className="text-2xl font-bold text-white">{say('Asset Inventory', 'Things you own')}</h1>
                    <p className="mt-2 text-sm text-slate-400">
                      {wording.assetsIntro}
                    </p>
                  </div>
                  {loading.ready && (
                    <div className="flex flex-col gap-3 sm:flex-row-reverse">
                      <button
                        onClick={openNewAsset}
                        className="flex items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-3 text-sm font-semibold text-slate-950 hover:bg-cyan-400"
                      >
                        <Plus size={17} /> {say('Add New Asset', 'Add something')}
                      </button>
                      <button
                        type="button"
                        onClick={() => setSpreadsheetOpen(true)}
                        className="flex items-center justify-center gap-2 rounded-lg border border-slate-700 px-4 py-3 text-sm font-medium text-slate-200 hover:bg-slate-800"
                      >
                        <FileSpreadsheet size={17} aria-hidden="true" /> Add from a spreadsheet
                      </button>
                    </div>
                  )}
                </section>

                <LoadError loading={loading} onRetry={loadData} />
                {!loading.ready && !loading.error && (
                  <p role="status" className="py-16 text-center text-sm text-slate-400">{say('Loading assets…', 'Loading your list…')}</p>
                )}

                {/* Nothing below shows until it has loaded: zeros would look like the data had gone. */}
                {loading.ready && (
                <>
                <section className="grid gap-4 sm:grid-cols-3">
                  <div className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
                    <p className="text-sm text-slate-400">{say('Total Assets', 'All')}</p>
                    <p className="mt-3 text-3xl font-bold text-white">{assets.length}</p>
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
                    <p className="text-sm text-slate-400">{say('Active Assets', 'In use')}</p>
                    <p className="mt-3 text-3xl font-bold text-emerald-400">
                      {assets.filter((asset) => asset.status === 'active').length}
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
                    <p className="text-sm text-slate-400">{say('High Criticality', 'Matter most')}</p>
                    <p className="mt-3 text-3xl font-bold text-red-400">
                      {assets.filter((asset) => asset.criticality === 'high').length}
                    </p>
                  </div>
                </section>

                <section className="overflow-hidden rounded-xl border border-slate-800 bg-[#0d1524]">
                  <div className="flex flex-col gap-4 border-b border-slate-800 p-5 lg:flex-row lg:items-center">
                    <div>
                      <h2 className="font-semibold text-white">{say('All Assets', 'Your list')}</h2>
                      <p className="mt-1 text-xs text-slate-400">
                        {filteredAssets.length} of {assets.length} {say('assets displayed', 'shown')}
                      </p>
                      <button type="button" onClick={() => setSettingUp({ guide: null })} className="mt-1 text-sm font-medium text-cyan-300 hover:underline">
                        Just bought something?
                      </button>
                    </div>
                    <div className="flex flex-1 flex-col gap-3 sm:flex-row lg:justify-end">
                      <div className="relative flex-1 lg:max-w-xs">
                        <Search size={17} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                        <input
                          value={search}
                          onChange={(event) => setSearch(event.target.value)}
                          placeholder={say('Search assets...', 'Search your list...')}
                          aria-label={say('Search assets', 'Search your list')}
                          className="w-full rounded-lg border border-slate-700 bg-slate-900 py-2.5 pl-10 pr-3 text-sm text-white outline-none focus:border-cyan-500"
                        />
                      </div>
                      <select
                        aria-label={say('Filter by criticality', 'Filter by how much it matters')}
                        value={criticalityFilter}
                        onChange={(event) => setCriticalityFilter(event.target.value)}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2.5 text-sm text-slate-300 outline-none focus:border-cyan-500"
                      >
                        <option value="all">{say('All criticality', 'Any importance')}</option>
                        <option value="high">High</option>
                        <option value="medium">Medium</option>
                        <option value="low">Low</option>
                      </select>
                      <select
                        aria-label="Filter by status"
                        value={statusFilter}
                        onChange={(event) => setStatusFilter(event.target.value)}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2.5 text-sm text-slate-300 outline-none focus:border-cyan-500"
                      >
                        <option value="all">All statuses</option>
                        {assetStatuses(say).map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                      </select>
                    </div>
                  </div>
                  <AssetTable
                    assets={filteredAssets}
                    onEdit={openEditAsset}
                    onDelete={(asset) => void handleDelete(asset)}
                    onAddFirst={assets.length ? undefined : openNewAsset}
                  />
                </section>
                {workspace.profile === 'personal' && (
                  <CheckedDevices listed={assets.map((asset) => asset.name)} onOpen={() => setActivePage('Devices')} />
                )}
                </>
                )}
              </>
            )}

            
            {/* Devices */}
            {activePage === 'Devices' && (
              <Devices
                user={user}
                start={deviceStart}
                listed={loading.ready && savedWorkspace?.profile === 'business' ? assets.map((asset) => asset.name) : null}
                onListed={() => void loadData()}
              />
            )}

            {/* Network (owners only) */}
            {activePage === 'Guides' && <Guides owner={user.role === 'owner'} userId={user.id} />}
            {activePage === 'Online accounts' && <OnlineAccounts user={user} />}
            {activePage === 'Network' && user.role === 'owner' && <Network onAddAsset={openAssetForm} />}

            {/* Domain check */}
            {activePage === 'Domain check' && <DomainCheck user={user} />}

            {/* Security Assessments */}
            {activePage === 'Security Assessments' && (
              <SecurityAssessments user={user} />
            )}

            {/* Remediation */}
            {activePage === 'Remediation' && (
              <Remediation />
            )}

            {/* Risk Register */}
            {activePage === 'Risk Register' && (
             <RiskRegister />
            )}

            {/* Reports */}
            {activePage === 'Reports' && (
              <Reports />
            )}

            {/* Audit Log (owners only) */}
            {activePage === 'Audit Log' && user.role === 'owner' && (
              <ActivityPage twoStep={Boolean(user.two_step_enabled_at)} />
            )}

            {/* Account */}
            {activePage === BAD_DAY && (
              <BadDayInside key={badDay.opened} user={user} onUserChange={onUserChange} startWith={badDay.startWith} />
            )}

            {activePage === 'Account' && (
              <>
                <Account user={user} onUserChange={onUserChange} onWorkspaceChange={setWorkspace} onOpenDomains={() => setActivePage('Domain check')} />
                {accountSection && <Arrive at={accountSection} onArrived={setAccountSection} />}
              </>
            )}

            {/* Admin (the server's admin only; the API refuses everyone else) */}
            {activePage === 'Admin' && user.is_admin && <Admin />}
            {activePage === 'Feedback' && user.is_admin && <AdminFeedback />}
              </Later>
            )}


            <footer className="flex flex-col justify-between gap-2 border-t border-slate-800 pt-5 text-xs text-slate-400 sm:flex-row print:hidden">
              <p>
                Security Hub ·{' '}
                <a href={PRIVACY_PATH} className="underline-offset-2 hover:text-slate-200 hover:underline">
                  Privacy
                </a>
              </p>
            </footer>
          </div>
        </main>
        {spreadsheetOpen && (
          <Later waiting={null}>
            <FromSpreadsheet
              listed={assets.map((asset) => asset.name)}
              onClose={() => setSpreadsheetOpen(false)}
              onAdded={() => void loadData()}
            />
          </Later>
        )}
        {wrappedOpen && <Later waiting={null}><Wrapped onClose={() => setWrappedOpen(false)} /></Later>}
      </div>

      {/* Add / Edit Asset Modal */}
      {settingUp && <SetupGuide guide={settingUp.guide} name={settingUp.name} onClose={() => setSettingUp(null)} />}

      {modalOpen && (
        <Modal onClose={closeModal} error={error}>
            <div className="flex items-center justify-between border-b border-slate-800 p-5">
              <div>
                <h2 className="text-lg font-semibold text-white">
                  {editingAsset ? say('Edit Asset', 'Edit') : say('Register New Asset', 'Add something you own')}
                </h2>
                <p className="mt-1 text-xs text-slate-400">
                  {say('Enter the asset information below.', 'Only the name is needed. Fill in the rest if you like.')}
                </p>
              </div>
              <button
                type="button"
                onClick={closeModal}
                aria-label="Close form"
                className="rounded-lg p-2 text-slate-400 hover:bg-slate-800"
              >
                <X size={20} aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={handleSave} className="space-y-5 p-5">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-2 text-sm text-slate-300">
                  {say('Asset Name *', 'Name *')}
                  <input
                    required
                    maxLength={160}
                    value={formData.name}
                    onChange={(event) => setFormData({ ...formData, name: event.target.value })}
                    placeholder={say('e.g. Office Laptop 03', 'e.g. Kitchen iPad')}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                  />
                </label>

                <label className="space-y-2 text-sm text-slate-300">
                  {say('Asset Type *', 'What is it? *')}
                  <select
                    required
                    value={formData.asset_type}
                    onChange={(event) => setFormData({ ...formData, asset_type: event.target.value })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                  >
                    <option>Laptop</option>
                    <option>Desktop</option>
                    <option>Server</option>
                    <option>Mobile Device</option>
                    <option>Tablet</option>
                    <option>Network Equipment</option>
                    <option>Printer</option>
                    <option>Cloud Resource</option>
                    <option>Software</option>
                    <option>Other</option>
                  </select>
                </label>

                <label className="space-y-2 text-sm text-slate-300">
                  {say('Criticality', 'How much does it matter?')}
                  <select
                    value={formData.criticality}
                    onChange={(event) => setFormData({ ...formData, criticality: event.target.value as AssetPayload['criticality'] })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                </label>

                <label className="space-y-2 text-sm text-slate-300 sm:col-span-2">
                  {say('Asset Status', 'Status')}
                  <select
                    value={formData.status}
                    onChange={(event) => setFormData({ ...formData, status: event.target.value as AssetPayload['status'] })}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                  >
                    {assetStatuses(say).map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                  </select>
                </label>

                <label className="space-y-2 text-sm text-slate-300 sm:col-span-2">
                  Notes
                  <textarea
                    rows={3}
                    value={formData.notes ?? ''}
                    onChange={(event) => setFormData({ ...formData, notes: event.target.value })}
                    placeholder={say('Additional asset details...', 'Anything worth remembering...')}
                    className="w-full resize-y rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                  />
                </label>

                {/* Open when something in it is filled in, so nothing is hidden while editing. */}
                <details open={hasMoreDetails(editingAsset)} className="sm:col-span-2">
                  <summary className="cursor-pointer py-3 text-sm font-medium text-cyan-300">
                    More details (optional): maker, model, system, owner
                  </summary>
                  <div className="mt-3 grid gap-4 sm:grid-cols-2">
                    <label className="space-y-2 text-sm text-slate-300">
                      Manufacturer
                      <input
                        value={formData.manufacturer ?? ''}
                        onChange={(event) => setFormData({ ...formData, manufacturer: event.target.value })}
                        placeholder="e.g. Dell"
                        className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                      />
                    </label>

                    <label className="space-y-2 text-sm text-slate-300">
                      Model
                      <input
                        value={formData.model ?? ''}
                        onChange={(event) => setFormData({ ...formData, model: event.target.value })}
                        placeholder="e.g. Latitude 5450"
                        className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                      />
                    </label>

                    <label className="space-y-2 text-sm text-slate-300">
                      Operating System
                      <input
                        value={formData.operating_system ?? ''}
                        onChange={(event) => setFormData({ ...formData, operating_system: event.target.value })}
                        placeholder="e.g. Windows 11 Pro"
                        className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                      />
                    </label>

                    <label className="space-y-2 text-sm text-slate-300">
                      OS Version
                      <input
                        value={formData.os_version ?? ''}
                        onChange={(event) => setFormData({ ...formData, os_version: event.target.value })}
                        placeholder="e.g. 24H2"
                        className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                      />
                    </label>

                    <label className="space-y-2 text-sm text-slate-300">
                      Assigned Owner
                      <input
                        value={formData.owner ?? ''}
                        onChange={(event) => setFormData({ ...formData, owner: event.target.value })}
                        placeholder="e.g. Jane Smith"
                        className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-3 text-white outline-none focus:border-cyan-500"
                      />
                    </label>
                  </div>
                </details>
              </div>

              <div className="flex flex-col-reverse gap-3 border-t border-slate-800 pt-5 sm:flex-row sm:justify-end">
                <button
                  type="button"
                  onClick={closeModal}
                  disabled={saving}
                  className="rounded-lg border border-slate-700 px-5 py-3 text-sm text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-cyan-500 px-5 py-3 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                >
                  {saving ? 'Saving...' : editingAsset ? 'Save Changes' : say('Register Asset', 'Add')}
                </button>
              </div>
            </form>
        </Modal>
      )}
    </div>
    </WorkspaceContext.Provider>
  )
}

export default App
