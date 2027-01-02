
import axios from 'axios'

import type { Account, CanSignIn, Happened } from '../data/badDay'
import { errorText, messageUnlessUnreachable } from '../utils/apiError'
import type { ScoreReason } from '../utils/scoreStory'
import { todayISO } from '../utils/dates'

export const api = axios.create({
  // Same-origin by default (Vite proxies /api to FastAPI; see vite.config.ts).
  // Set VITE_API_URL to call an API elsewhere.
  baseURL: import.meta.env.VITE_API_URL ?? '/api',
  headers: {
    'Content-Type': 'application/json',
    // Required by the API on every state-changing request (CSRF protection).
    'X-Requested-With': 'SecurityHub',
  },
  // Send the HttpOnly session cookie with every request.
  withCredentials: true,
  timeout: 10000,
})

/** Fired when the API says the session is gone, so the app can show sign-in. */
export const AUTH_EXPIRED_EVENT = 'securityhub:auth-expired'

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const url: string = error?.config?.url ?? ''

    if (error?.response?.status === 401 && !url.startsWith('/auth/')) {
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT))
    }

    return Promise.reject(error)
  },
)

/** The API's error message, if it sent one. */
export function apiErrorMessage(error: unknown, fallback: string): string {
  return errorText(error, fallback, import.meta.env.DEV)
}

/** Your own message for a failed request, or "couldn't reach Security Hub" if there was no answer. */
export function requestErrorMessage(error: unknown, message: string): string {
  return messageUnlessUnreachable(error, message, import.meta.env.DEV)
}

// -----------------------------------------
// Authentication
// -----------------------------------------

export type UserRole = 'owner' | 'member' | 'viewer'

export interface User {
  id: number
  email: string
  name: string
  role: UserRole
  is_active: boolean
  must_change_password: boolean
  created_at: string
  last_login_at: string | null
  /** The server's admin. Only on your own account (sign-in, /auth/me), never in the People list. */
  is_admin?: boolean
  /** A shared server (only on your own account): its runner does the backups, so the app doesn't offer them. */
  server_hosted?: boolean
  /** When two-step sign-in was turned on; null when it's off. */
  two_step_enabled_at?: string | null
  /** Nobody has shown yet that this address is theirs. Only true where email is set up. */
  email_unconfirmed?: boolean
}

export interface AuthStatus {
  setup_required: boolean
  // Anyone can create their own workspace (a shared server with SIGNUP_MODE=open).
  signup_open: boolean
  // closed, invite (only with a sign-up link from the admin) or open.
  signup_mode: SignupMode
  /** This server shows the demo at /demo. */
  demo?: boolean
  /** Whether "Forgot your password?" can email a code. */
  reset_by_email: EmailDelivery
  user: User | null
}

/** caught: kept on the computer that runs Security Hub, because email isn't set up. */
export type EmailDelivery = 'sent' | 'caught' | 'unavailable'

export type SignupMode = 'closed' | 'invite' | 'open'

export async function getAuthStatus(): Promise<AuthStatus> {
  const response = await api.get('/auth/status')
  return response.data
}

export async function setupOwner(data: {
  name: string
  email: string
  password: string
  profile: 'personal' | 'business'
  country: string | null
}): Promise<User> {
  const response = await api.post('/auth/setup', data)
  return response.data
}

/** Create a new workspace with this person as its owner. In invite mode, `signup_token` is required. */
export async function signUp(data: Parameters<typeof setupOwner>[0] & { signup_token?: string }): Promise<User> {
  const response = await api.post('/auth/signup', data)
  return response.data
}

/** The password was right; a code finishes signing in. The ticket is in an HttpOnly cookie. */
export interface TwoStepRequired {
  two_step_required: true
}

export async function login(email: string, password: string): Promise<User | TwoStepRequired> {
  const response = await api.post('/auth/login', { email, password })
  return response.data
}

export function needsTwoStep(result: User | TwoStepRequired): result is TwoStepRequired {
  return 'two_step_required' in result
}

/** The second step of signing in: an authenticator code or a recovery code. */
export async function finishTwoStep(code: string): Promise<User> {
  const response = await api.post('/auth/login/two-step', { code })
  return response.data
}

// -----------------------------------------
// Two-step sign-in settings (see backend/app/two_step_api.py)
// -----------------------------------------

export interface TwoStepStatus {
  enabled: boolean
  enabled_at: string | null
  recovery_codes_left: number
  /** Off, but a setup started in the last 15 minutes: Continue shows the same key. */
  setup_pending: boolean
}

/** Shown once while setting up; never stored by the browser (Cache-Control: no-store). */
export interface TwoStepSetup {
  /** The QR code as an SVG data URI, drawn on the server. */
  qr_image: string
  key: string
  setup_link: string
}

export async function getTwoStep(): Promise<TwoStepStatus> {
  const response = await api.get<TwoStepStatus>('/auth/two-step')
  return response.data
}

export async function startTwoStep(password: string): Promise<TwoStepSetup> {
  const response = await api.post<TwoStepSetup>('/auth/two-step/start', { password })
  return response.data
}

/** Returns the recovery codes: the only time they're shown. */
export async function enableTwoStep(code: string): Promise<string[]> {
  const response = await api.post<{ codes: string[] }>('/auth/two-step/enable', { code })
  return response.data.codes
}

export async function disableTwoStep(password: string, code: string): Promise<void> {
  await api.post('/auth/two-step/disable', { password, code })
}

export async function newRecoveryCodes(password: string, code: string): Promise<string[]> {
  const response = await api.post<{ codes: string[] }>('/auth/two-step/recovery-codes', { password, code })
  return response.data.codes
}

/** Owners: for a member who lost their phone and recovery codes. Needs the owner's own code. */
export async function disableMemberTwoStep(userId: number, code: string): Promise<User> {
  const response = await api.post<User>(`/users/${userId}/two-step/disable`, { code })
  return response.data
}

// -----------------------------------------
// Your own email address (see backend/app/email_address_api.py)
// -----------------------------------------

/** A code that can still be typed in. Never the code itself. */
export interface WaitingCode {
  reference: string
  expires_at: string
  tries_left: number
  not_sent: boolean
}

export interface EmailAddressStatus {
  email: string
  confirmed: boolean
  delivery: EmailDelivery
  waiting: WaitingCode | null
  /** A new address that's waiting for the code we sent there. */
  changing: (WaitingCode & { new_email: string }) | null
}

export async function getEmailAddress(): Promise<EmailAddressStatus> {
  const response = await api.get<EmailAddressStatus>('/auth/email')
  return response.data
}

export async function sendEmailCode(): Promise<EmailAddressStatus> {
  const response = await api.post<EmailAddressStatus>('/auth/email/send-code')
  return response.data
}

export async function confirmEmail(code: string): Promise<EmailAddressStatus> {
  const response = await api.post<EmailAddressStatus>('/auth/email/confirm', { code })
  return response.data
}

/** Emails a code to the new address. Nothing changes until it's typed in. */
export async function askToChangeEmail(newEmail: string, currentPassword: string, code?: string): Promise<EmailAddressStatus> {
  const response = await api.post<EmailAddressStatus>('/auth/email/change', {
    new_email: newEmail, current_password: currentPassword, code,
  })
  return response.data
}

export async function finishChangingEmail(code: string): Promise<EmailAddressStatus> {
  const response = await api.post<EmailAddressStatus>('/auth/email/change/confirm', { code })
  return response.data
}

export async function stopChangingEmail(): Promise<EmailAddressStatus> {
  const response = await api.delete<EmailAddressStatus>('/auth/email/change')
  return response.data
}

// -----------------------------------------
// "Forgot your password?" (see backend/app/password_reset_api.py)
// -----------------------------------------

/** Where this browser is up to. Never says whether the account exists. */
export interface ResetProgress {
  step: 'email' | 'code' | 'password'
  reference: string | null
  expires_at: string | null
}

export async function getReset(): Promise<ResetProgress> {
  const response = await api.get<ResetProgress>('/auth/reset')
  return response.data
}

export async function askForReset(email: string): Promise<ResetProgress> {
  const response = await api.post<ResetProgress>('/auth/reset', { email })
  return response.data
}

export async function sendResetCode(code: string): Promise<ResetProgress> {
  const response = await api.post<ResetProgress>('/auth/reset/code', { code })
  return response.data
}

export async function chooseNewPassword(newPassword: string): Promise<void> {
  await api.post('/auth/reset/password', { new_password: newPassword })
}

export async function logout(): Promise<void> {
  await api.post('/auth/logout')
}

// After sign-in: was this password found on the leaked-password list?
// found is null when it isn't known (not checked, or the check was unavailable).
export async function getPasswordWarning(): Promise<{ found: boolean | null }> {
  const response = await api.get<{ found: boolean | null }>('/auth/password-warning')
  return response.data
}

// Not now: hide the warning until the next sign-in.
export async function dismissPasswordWarning(): Promise<void> {
  await api.post('/auth/password-warning/dismiss')
}

/** Your own name. */
export async function changeMyName(name: string): Promise<User> {
  const response = await api.patch('/auth/me', { name })
  return response.data
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
  code?: string,
): Promise<User> {
  const response = await api.post('/auth/change-password', {
    current_password: currentPassword,
    new_password: newPassword,
    code: code || null,
  })
  return response.data
}

export async function getUsers(): Promise<User[]> {
  const response = await api.get('/users')
  return response.data
}

export async function createUser(data: {
  name: string
  email: string
  role: UserRole
  temporary_password: string
}): Promise<User> {
  const response = await api.post('/users', data)
  return response.data
}

export async function updateUser(
  id: number,
  data: Partial<Pick<User, 'name' | 'role' | 'is_active'>>,
): Promise<User> {
  const response = await api.patch(`/users/${id}`, data)
  return response.data
}

export async function resetUserPassword(
  id: number,
  temporaryPassword: string,
): Promise<User> {
  const response = await api.post(`/users/${id}/reset-password`, {
    temporary_password: temporaryPassword,
  })
  return response.data
}

export async function deleteUser(id: number): Promise<void> {
  await api.delete(`/users/${id}`)
}

// Sign-in history (see backend/app/login_events.py)

export type LoginOutcome = 'success' | 'wrong_password' | 'deactivated' | 'rate_limited' | 'unknown_account' | 'wrong_code' | 'code_locked'

export interface LoginEvent {
  id: number
  occurred_at: string
  outcome: LoginOutcome
  ip_address: string | null
  browser: string | null
  os: string | null
  device_type: 'phone' | 'tablet' | 'computer' | 'unknown'
  city: string | null
  country: string | null
  new_device: boolean
}

export interface WorkspaceLoginEvent extends LoginEvent {
  user_id: number | null
  user_name: string | null
  user_email: string | null
}

export interface RepeatedFailures {
  user_id: number
  name: string
  email: string
  failures: number
  addresses: number
  locked_for_seconds: number
}

export interface WorkspaceLoginEvents {
  items: WorkspaceLoginEvent[]
  next_before_id: number | null
  repeated_failures: RepeatedFailures[]
}

/** Your own recent sign-ins (everyone). */
export async function getMySignIns(): Promise<LoginEvent[]> {
  const response = await api.get<LoginEvent[]>('/auth/sign-ins')
  return response.data
}

/** End your other sessions; this browser stays signed in. */
export async function signOutOthers(): Promise<number> {
  const response = await api.post<{ signed_out: number }>('/auth/sign-out-others')
  return response.data.signed_out
}

/** What Security Hub knows about your last 30 days (see backend/app/bad_day.py). */
export interface Noticed {
  days: number
  new_devices: LoginEvent[]
  wrong_passwords: number
  wrong_codes: number
  changes: { action: string; occurred_at: string; by_you: boolean }[]
  devices: { name: string; kind: 'computer' | 'phone'; to_fix: number | null; checked_at: string | null }[]
}

/** Where you were in "I think I got hacked". Only you can see it. */
export interface BadDayProgress {
  started_at: string
  changed_at: string
  finished_at: string | null
  owner_told: boolean
  /** null with `unreadable` when the data key it needs isn't here. */
  answers: {
    happened: Happened[]
    accounts: Account[]
    can_sign_in: CanSignIn | null
    in_us: boolean
    marks: Record<string, { as: 'done' | 'skipped'; at: string }>
  } | null
  unreadable: boolean
}

export async function getBadDay(): Promise<BadDayProgress | null> {
  const response = await api.get<BadDayProgress | null>('/bad-day')
  return response.data
}

/** Which owners would see that you started, and whether that's up to you. */
export interface WhoKnows {
  names: string[]
  choice: 'always' | 'ask' | 'nobody'
}

export async function getWhoKnows(): Promise<WhoKnows> {
  const response = await api.get<WhoKnows>('/bad-day/who-knows')
  return response.data
}

export async function saveBadDay(progress: {
  happened: Happened[]
  accounts: Account[]
  can_sign_in: CanSignIn | null
  in_us: boolean
  marks: Record<string, 'done' | 'skipped'>
  finished: boolean
  /** At home, whether the other owners may know. Only counts the first time. */
  tell_owner: boolean | null
}): Promise<BadDayProgress> {
  const response = await api.put<BadDayProgress>('/bad-day', progress)
  return response.data
}

export async function forgetBadDay(): Promise<void> {
  await api.delete('/bad-day')
}

export async function getNoticed(): Promise<Noticed> {
  const response = await api.get<Noticed>('/bad-day/noticed')
  return response.data
}

/** Everyone's sign-ins in this workspace (owners only). */
export async function getWorkspaceSignIns(params: {
  user_id?: number
  outcome?: LoginOutcome
  failed_only?: boolean
  before_id?: number
} = {}): Promise<WorkspaceLoginEvents> {
  const response = await api.get<WorkspaceLoginEvents>('/sign-ins', { params })
  return response.data
}

// Invite links (see backend/app/invites.py)

export interface Invite {
  id: number
  role: UserRole
  label: string | null
  created_at: string
  expires_at: string
  created_by: string | null
}

export interface InvitePreview {
  workspace_name: string | null
  profile: 'personal' | 'business'
  role: UserRole
  invited_by: string | null
  expires_at: string
}

export async function getInvites(): Promise<Invite[]> {
  const response = await api.get<Invite[]>('/invites')
  return response.data
}

/** The token is shown only in this response; build the link from it. */
export async function createInvite(data: { role: UserRole; label?: string }): Promise<Invite & { token: string }> {
  const response = await api.post<Invite & { token: string }>('/invites', data)
  return response.data
}

export async function cancelInvite(id: number): Promise<void> {
  await api.delete(`/invites/${id}`)
}

export async function checkInvite(token: string): Promise<InvitePreview> {
  const response = await api.post<InvitePreview>('/invites/check', { token })
  return response.data
}

export async function acceptInvite(data: {
  token: string
  name: string
  email: string
  password: string
}): Promise<User> {
  const response = await api.post<User>('/invites/accept', data)
  return response.data
}

/** The link someone opens to accept. The token goes after "#", so it's never sent to a server. */
export function inviteLink(token: string): string {
  return `${window.location.origin}${window.location.pathname}#invite=${encodeURIComponent(token)}`
}

/** The invite token in this page's address, if it was opened from an invite link. */
export function inviteTokenFromLocation(): string | null {
  const match = /^#invite=([^&]+)$/.exec(window.location.hash)
  return match ? decodeURIComponent(match[1]) : null
}

/** Remove the invite token from the address bar and history. */
export function clearInviteFromLocation(): void {
  window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
}

export interface Asset {
  id: number
  name: string
  asset_type: string
  manufacturer: string | null
  model: string | null
  operating_system: string | null
  os_version: string | null
  owner: string | null
  criticality: 'low' | 'medium' | 'high'
  status: string
  notes: string | null
  created_at: string
  updated_at: string
}

export interface DashboardData {
  assets_tracked: number
  high_criticality_assets: number
  controls_assessed: number
  controls_needing_attention: number
  open_risks: number
  note?: string
}

export interface PaginatedAssets {
  items: Asset[]
  total: number
  skip: number
  limit: number
}

export async function getDashboard(): Promise<DashboardData> {
  const response = await api.get('/dashboard')
  return response.data
}

export async function getAssets(
  skip = 0,
  limit = 50,
): Promise<PaginatedAssets> {
  const response = await api.get('/assets', {
    params: { skip, limit },
  })

  return response.data
}

/** Every asset, following the API's pagination (max 100 per page). */
export async function getAllAssets(): Promise<Asset[]> {
  const pageSize = 100
  const assets: Asset[] = []

  for (let skip = 0; ; skip += pageSize) {
    const page = await getAssets(skip, pageSize)
    assets.push(...page.items)
    if (page.items.length < pageSize || assets.length >= page.total) break
  }

  return assets
}

export interface AssetPayload {
  name: string
  asset_type: string
  manufacturer?: string | null
  model?: string | null
  operating_system?: string | null
  os_version?: string | null
  owner?: string | null
  criticality: 'low' | 'medium' | 'high'
  status: 'active' | 'inactive' | 'maintenance' | 'retired' | 'lost'
  notes?: string | null
}

export async function createAsset(data: AssetPayload): Promise<Asset> {
  const response = await api.post('/assets', data)
  return response.data
}

/** Adds the whole list, or none of it. */
export async function importAssets(assets: AssetPayload[]): Promise<Asset[]> {
  const response = await api.post('/assets/import', { assets })
  return response.data
}

export async function updateAsset(
  id: number,
  data: Partial<AssetPayload>,
): Promise<Asset> {
  const response = await api.patch(`/assets/${id}`, data)
  return response.data
}

export async function deleteAsset(id: number): Promise<void> {
  await api.delete(`/assets/${id}`)
}

export interface Risk {
  id: number
  title: string
  description: string
  likelihood: 'low' | 'medium' | 'high'
  impact: 'low' | 'medium' | 'high'
  status: 'open' | 'in_progress' | 'mitigated' | 'accepted'
  action: string | null
  created_at: string
  updated_at: string
}

export interface RiskPayload {
  title: string
  description: string
  likelihood: 'low' | 'medium' | 'high'
  impact: 'low' | 'medium' | 'high'
  status: 'open' | 'in_progress' | 'mitigated' | 'accepted'
  action?: string | null
}

export async function getRisks(): Promise<Risk[]> {
  const response = await api.get('/risks')
  return response.data
}

export async function createRisk(data: RiskPayload): Promise<Risk> {
  const response = await api.post('/risks', data)
  return response.data
}

export async function updateRisk(
  id: number,
  data: Partial<RiskPayload>,
): Promise<Risk> {
  const response = await api.patch(`/risks/${id}`, data)
  return response.data
}

export async function deleteRisk(id: number): Promise<void> {
  await api.delete(`/risks/${id}`)
}

export type AssessmentStatus =
  | 'not_assessed'
  | 'in_place'
  | 'needs_improvement'
  | 'not_in_place'
  | 'not_applicable'

export type EvidenceStatus = 'not_provided' | 'customer_reported' | 'reviewed'

export interface Assessment {
  id: number
  control_key: string
  title: string
  status: AssessmentStatus
  evidence_status: EvidenceStatus
  notes: string | null
  assessed_at: string
}

export interface AssessmentPayload {
  control_key: string
  title: string
  status: AssessmentStatus
  evidence_status: EvidenceStatus
  notes?: string | null
}

export type AssessmentUpdate = Partial<Omit<AssessmentPayload, 'control_key'>>

export async function getAssessments(): Promise<Assessment[]> {
  const response = await api.get('/assessments')
  return response.data
}

export async function createAssessment(
  data: AssessmentPayload,
): Promise<Assessment> {
  const response = await api.post('/assessments', data)
  return response.data
}

export async function updateAssessment(
  id: number,
  data: AssessmentUpdate,
): Promise<Assessment> {
  const response = await api.patch(`/assessments/${id}`, data)
  return response.data
}

export async function deleteAssessment(id: number): Promise<void> {
  await api.delete(`/assessments/${id}`)
}

export type RemediationStatus = 'todo' | 'in_progress' | 'blocked' | 'done'

export type RemediationPriority = 'low' | 'medium' | 'high'

export interface RemediationAction {
  id: number
  title: string
  description: string | null
  owner: string | null
  due_date: string | null // YYYY-MM-DD
  priority: RemediationPriority
  status: RemediationStatus
  risk_id: number | null
  control_key: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface RemediationPayload {
  title: string
  description?: string | null
  owner?: string | null
  due_date?: string | null
  priority: RemediationPriority
  status: RemediationStatus
  risk_id?: number | null
  control_key?: string | null
}

export async function getRemediationActions(): Promise<RemediationAction[]> {
  const response = await api.get('/remediation')
  return response.data
}

export async function createRemediationAction(
  data: RemediationPayload,
): Promise<RemediationAction> {
  const response = await api.post('/remediation', data)
  return response.data
}

export async function updateRemediationAction(
  id: number,
  data: Partial<RemediationPayload>,
): Promise<RemediationAction> {
  const response = await api.patch(`/remediation/${id}`, data)
  return response.data
}

export async function deleteRemediationAction(id: number): Promise<void> {
  await api.delete(`/remediation/${id}`)
}

// -----------------------------------------
// Audit log (owners only)
// -----------------------------------------

export type AuditCategory =
  | 'auth'
  | 'online_account'
  | 'leaving'
  | 'user'
  | 'asset'
  | 'assessment'
  | 'risk'
  | 'remediation'
  | 'device'
  | 'domain'
  | 'backup'
  | 'audit'
  | 'email'
  | 'admin'
  | 'network'
  | 'workspace'

/** Each changed field as [before, after]. A create has null before; a delete has null after. */
export type AuditChanges = Record<string, [unknown, unknown]>

export interface AuditEvent {
  id: number
  occurred_at: string
  actor_user_id: number | null
  actor_email: string | null
  action: string
  entity_type: string | null
  entity_id: string | null
  summary: string
  changes: AuditChanges | null
  ip_address: string | null
  user_agent: string | null
}

export interface AuditPage {
  items: AuditEvent[]
  next_before_id: number | null
}

export interface AuditFilters {
  category?: AuditCategory
  actor_user_id?: number
  q?: string
  /** ISO timestamps; since is inclusive, until is exclusive. */
  since?: string
  until?: string
}

export async function getAuditEvents(
  filters: AuditFilters,
  beforeId?: number,
  limit = 50,
): Promise<AuditPage> {
  const response = await api.get<AuditPage>('/audit', {
    params: { ...filters, before_id: beforeId, limit },
  })
  return response.data
}

/** A file that needs the password again, and `code` when two-step sign-in is on. */
function askForFile(path: string, password: string, code?: string, options: { params?: object; timeout?: number } = {}) {
  return api.post<Blob>(path, { password, code }, { ...options, responseType: 'blob' }).catch(async (error: unknown) => {
    // A file was expected, so the reason ("That password isn't right.") arrives as one too.
    if (axios.isAxiosError(error) && error.response?.data instanceof Blob) {
      error.response.data = await error.response.data.text().then(JSON.parse).catch(() => null)
    }
    throw error
  })
}

/** Downloads the filtered log as a CSV file. The export is itself recorded in the log. */
export async function downloadAuditCsv(filters: AuditFilters, password: string, code?: string): Promise<void> {
  const response = await askForFile('/audit/export.csv', password, code, { params: filters, timeout: 60000 })

  // Named by the person's own date: the server's can already be tomorrow.
  saveDownload(response.data, null, `audit-log-${todayISO()}.csv`)
}

/** Save a downloaded file, using the server's file name when it sent one. */
function saveDownload(data: Blob, disposition: unknown, fallbackName: string) {
  const filename = /filename="?([^";]+)"?/.exec(String(disposition ?? ''))?.[1] ?? fallbackName

  const url = URL.createObjectURL(data)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// -----------------------------------------
// Backups (owners only)
// -----------------------------------------

export type BackupKind = 'auto' | 'manual' | 'pre-upgrade' | 'pre-restore'

export interface BackupFile {
  name: string
  kind: BackupKind
  created_at: string
  size_bytes: number
  /** The file itself holds readable values. Restoring it encrypts them. */
  before_encryption: boolean
}

export interface BackupStatus {
  /** Identifies the data key in use. Never the key itself. */
  encryption_fingerprint: string | null
  /** False when the app uses a database server instead of a SQLite file. */
  supported: boolean
  /** True while the app server is making daily backups. */
  automatic: boolean
  keep_automatic: number
  directory: string | null
  last_backup_at: string | null
  backups: BackupFile[]
}

export async function getBackups(): Promise<BackupStatus> {
  const response = await api.get<BackupStatus>('/backups')
  return response.data
}

export async function createBackup(): Promise<BackupFile> {
  const response = await api.post<BackupFile>('/backups')
  return response.data
}

/** `code`: when two-step sign-in is on. */
export async function downloadBackup(name: string, password: string, code?: string): Promise<void> {
  const response = await askForFile(`/backups/${encodeURIComponent(name)}/download`, password, code, { timeout: 300000 })
  saveDownload(response.data, response.headers['content-disposition'], name)
}

/** The password again (and the two-step code when it's on). The answer is good for one restore, for 10 minutes. */
export async function allowRestore(password: string, code?: string): Promise<string> {
  const response = await api.post<{ permission: string }>('/backups/restore/permission', { password, code })
  return response.data.permission
}

/** Replaces ALL data with the backup. Everyone is signed out afterwards. */
export async function restoreBackup(file: File, permission: string): Promise<{ previous_data_backup: string }> {
  const response = await api.post<{ previous_data_backup: string }>('/backups/restore', file, {
    params: { filename: file.name },
    headers: { 'Content-Type': 'application/octet-stream', 'X-Restore-Permission': permission },
    timeout: 600000,
  })
  return response.data
}

/** Show the sign-in screen with a message explaining why. */
export function endSession(notice: string) {
  window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT, { detail: notice }))
}

// -----------------------------------------
// Overview: security score
// -----------------------------------------

export interface SecurityScore {
  score: number
  controls_points: number
  risks_points: number
  actions_points: number
  controls_max: number
  risks_max: number
  actions_max: number
  controls_counted: number
  controls_in_place: number
  controls_needs_improvement: number
  controls_not_in_place: number
  controls_not_assessed: number
  controls_not_applicable: number
  open_risks: { critical: number; high: number; medium: number; low: number }
  overdue_actions: number
  // null until a paired device has reported a pass or fail (devices_max is then 0)
  devices_points: number | null
  devices_max: number
  devices_reporting: number
  device_checks_passed: number
  device_checks_failed: number
  // Self-checked phones and tablets, counted at half weight while under 180
  // days old. The server always sends these; older saved data may not have them.
  self_checked_devices?: number
  self_checks_done?: number
  self_checks_not_done?: number
  /** Phones and tablets whose latest check is too old to count. */
  self_checks_stale?: number
  /** null while the Network page has no score (network_max is then 0). */
  network_points: number | null
  network_max: number
  /** The network score itself, out of 100. */
  network_score: number | null
  /** null until enough online accounts are listed (accounts_max is then 0). */
  accounts_points: number | null
  accounts_max: number
}

export interface ScorePoint {
  recorded_at: string
  score: number
  why: ScoreReason[]
}

/** Something that raises the security score (backend/app/score_up.py). */
export interface ScoreThing {
  kind: 'account' | 'computer' | 'phone' | 'late' | 'risk' | 'control' | 'question'
  page: 'Online accounts' | 'Devices' | 'Remediation' | 'Risk Register' | 'Security Assessments'
  /** Its name or title. Null for the checklist's own controls: those titles are in data/controls.ts. */
  name: string | null
  count: number | null
  control: string | null
  /** On top of the ones before it. */
  gain: number
}

export interface OverviewData {
  /** Null until at least one control has been assessed. */
  score: SecurityScore | null
  /** The score once all of these are done, worked out by the real scoring. Null without a score. */
  up: { score: number; things: ScoreThing[] } | null
  /** Changes in the window, plus the value in force when it began. */
  history: ScorePoint[]
}

export async function getOverview(days = 365): Promise<OverviewData> {
  const response = await api.get<OverviewData>('/overview', { params: { days } })
  return response.data
}

// -----------------------------------------
// Workspace settings
// -----------------------------------------

export type WorkspaceProfile = 'personal' | 'business'

export interface WorkspaceSettings {
  profile: WorkspaceProfile
  name: string | null
  country: string | null
  /** Count how often pages are used, for the owners. */
  count_pages: boolean
}

export async function getWorkspace(): Promise<WorkspaceSettings> {
  const response = await api.get<WorkspaceSettings>('/workspace')
  return response.data
}

/** Owners only. */
export async function updateWorkspace(data: Partial<WorkspaceSettings>): Promise<WorkspaceSettings> {
  const response = await api.patch<WorkspaceSettings>('/workspace', data)
  return response.data
}

// -----------------------------------------
// Reminders (the header bell)
// -----------------------------------------

export type ReminderPage =
  | 'Remediation' | 'Risk Register' | 'Security Assessments' | 'Account' | 'Devices' | 'Wrapped' | 'Domain check'
  | 'Two-step sign-in' | 'Change password' | 'Your email address' | 'Network' | 'Online accounts' | 'Family helper'
  | 'Guides' | 'Overview'

export interface Reminder {
  key: string
  kind:
    | 'task_overdue' | 'task_due_soon' | 'risk_stale' | 'checklist_review' | 'backup' | 'backup_copy'
    | 'device_quiet' | 'device_failing' | 'device_outdated' | 'wrapped' | 'domain_certificate'
    | 'phone_to_fix' | 'phone_recheck' | 'two_step_off' | 'two_step_alert' | 'email_unconfirmed'
    | 'network_new' | 'network_weakness' | 'network_door' | 'new_sign_in' | 'bad_day' | 'breach' | 'helper_waiting' | 'guide' | 'calendar' | 'app_weakness'
  severity: 'urgent' | 'warning' | 'info'
  title: string
  detail: string
  page: ReminderPage
  on: string | null // YYYY-MM-DD
}

export interface Reminders {
  items: Reminder[]
  /** How many are dismissed or snoozed right now. */
  hidden: number
}

/** today is the browser's own date (YYYY-MM-DD), so due dates follow local time. */
export async function getReminders(today: string): Promise<Reminders> {
  const response = await api.get<Reminders>('/reminders', { params: { today, utc_offset_minutes: -new Date().getTimezoneOffset() } })
  return response.data
}

export async function dismissReminder(key: string): Promise<void> {
  await api.post('/reminders/dismiss', { key })
}

/** Hide until the given date (YYYY-MM-DD), in the browser's own calendar. */
export async function snoozeReminder(key: string, until: string): Promise<void> {
  await api.post('/reminders/snooze', { key, until, today: todayISO() })
}

export async function restoreReminder(key: string): Promise<void> {
  await api.post('/reminders/restore', { key })
}

export async function restoreAllReminders(): Promise<void> {
  await api.post('/reminders/restore-all')
}

// -----------------------------------------
// Security Wrapped (a month in summary; backend/app/wrapped.py)
// -----------------------------------------

export type ScorePart = 'controls' | 'devices' | 'network' | 'accounts' | 'risks' | 'actions'

export interface WrappedParts {
  score: number
  controls_points: number
  risks_points: number
  actions_points: number
  devices_points: number | null
  network_points: number | null
  accounts_points: number | null
  controls_max: number
  risks_max: number
  actions_max: number
  devices_max: number
  network_max: number
  accounts_max: number
}

export type WrappedWin =
  | { kind: 'score_rise'; rise: number; part: ScorePart; on: string }
  | { kind: 'risk_mitigated'; title: string; level: 'critical' | 'high' | 'medium' | 'low' }

export interface Wrapped {
  month: string // YYYY-MM
  first_month: string | null
  /** False for the current month, counted up to today. */
  complete: boolean
  through: string // YYYY-MM-DD
  profile: WorkspaceProfile
  quiet: boolean
  score_start: number | null
  score_end: number | null
  end_parts: WrappedParts | null
  devices_joined_on: string | null
  network_joined_on: string | null
  accounts_joined_on: string | null
  actions_completed: number
  risks_mitigated: number
  controls_in_place: number
  biggest_win: WrappedWin | null
  clear_days: number
  scored_days: number
  devices: { steady: number; tracked: number; not_enough_history: number }
  top_closers: { name: string; closed: number }[]
}

/** month is YYYY-MM in the browser's calendar; the UTC offset places its edges. */
export async function getWrapped(month: string): Promise<Wrapped> {
  const response = await api.get<Wrapped>('/wrapped', {
    params: { month, utc_offset_minutes: -new Date().getTimezoneOffset() },
  })
  return response.data
}

// -----------------------------------------
// Devices (paired with the checker in agent/)
// -----------------------------------------

export type DeviceCheckStatus = 'pass' | 'fail' | 'unknown'

export interface DeviceCheck {
  id: string
  title: string
  status: DeviceCheckStatus
  evidence: string
  fix: string | null
}

export interface DeviceReport {
  received_at: string
  collected_at: string
  checker_version: string
  passed: number
  failed: number
  unknown: number
  checks: DeviceCheck[]
  /** The details are encrypted and this site can’t open them, so `checks` is empty. */
  unreadable: boolean
}

export interface DeviceApp {
  key: string
  name: string
  version: string
  /** Since when this version is there, as far as the server knows. */
  since: string
  /** Listed after that: it may be affected. */
  may: { id: string; name: string; added: string } | null
}

export interface DeviceAppList {
  /** Null: the server has no public list, so nothing was compared. */
  list_date: string | null
  apps: DeviceApp[]
}

export interface Device {
  id: number
  name: string
  platform: string
  model: string
  os_name: string
  os_version: string
  paired_at: string
  last_report_at: string | null
  latest_report: DeviceReport | null
  /** A newer checker version this Security Hub offers, if the device's is older. */
  checker_update: string | null
  /** Null: its checker doesn't look at apps yet. */
  apps?: DeviceAppList | null
}

export interface PairingCode {
  code: string
  expires_at: string
}

export async function getDevices(): Promise<Device[]> {
  const response = await api.get<Device[]>('/devices')
  return response.data
}

/** Owners only. A one-time code for the checker's --pair option, valid for 15 minutes. */
export async function createPairingCode(): Promise<PairingCode> {
  const response = await api.post<PairingCode>('/devices/pairing-codes')
  return response.data
}

export interface InstallCommand {
  platform: 'macos' | 'windows'
  command: string
  sha256: string
  version: string
  size: number
}

// The one command that downloads the checker from this Security Hub, checks
// it, and pairs (see backend/app/checker_download.py). Owners only.
export async function getInstallCommand(
  platform: 'macos' | 'windows',
  code: string,
  server: string,
  schedule: boolean,
): Promise<InstallCommand> {
  const response = await api.get<InstallCommand>('/devices/install-command', {
    params: { platform, code, server, schedule },
  })
  return response.data
}

// The command that updates a device's checker and sends a report with its
// existing pairing (nothing is paired again). Owners only.
export async function getUpdateCommand(deviceId: number, server: string, schedule: boolean): Promise<InstallCommand> {
  const response = await api.get<InstallCommand>(`/devices/${deviceId}/update-command`, { params: { server, schedule } })
  return response.data
}

export async function renameDevice(id: number, name: string): Promise<Device> {
  const response = await api.patch<Device>(`/devices/${id}`, { name })
  return response.data
}

/** Removes the device and its reports; its token stops working. */
export async function removeDevice(id: number): Promise<void> {
  await api.delete(`/devices/${id}`)
}

// -----------------------------------------
// Domain check (see backend/app/domains_api.py)
// -----------------------------------------

export type DomainSeverity = 'critical' | 'high' | 'medium' | 'low' | 'info'

export interface DomainCheckResult {
  key: string
  title: string
  severity: DomainSeverity
  status: 'pass' | 'fail' | 'unknown' | 'info'
  detail: string
  fix: string
}

export interface DomainScanSummary {
  id: number
  run_at: string
  kind: 'basic' | 'verified'
  score: number | null
  certificate_expires_at: string | null
}

export interface DomainScan extends DomainScanSummary {
  results: DomainCheckResult[]
  /** The details are encrypted and this site can’t open them, so `results` is empty. */
  unreadable: boolean
}

export interface Domain {
  id: number
  name: string
  created_at: string
  verified_at: string | null
  /** The TXT record to add at the domain to verify it (this workspace's own). */
  verification_record: string
  /** When the next full check is allowed, if not now. */
  next_verified_scan_at: string | null
  latest_scan: DomainScan | null
  /** Oldest first, up to 100. */
  history: DomainScanSummary[]
  /** While an owner has its certificate watched. */
  certificate_watch?: { checked_at: string | null; expires_at: string | null; problem: 'not_valid' | 'no_answer' | 'refused' | null } | null
}

// A check can take up to about 25 seconds (several lookups and requests run side by side).
const DOMAIN_CHECK_TIMEOUT_MS = 45000

export async function getDomains(): Promise<Domain[]> {
  const response = await api.get<Domain[]>('/domains')
  return response.data
}

/** Owners only. */
export async function addDomain(name: string): Promise<Domain> {
  const response = await api.post<Domain>('/domains', { name })
  return response.data
}

/** Owners only. Removes the domain and all its results. */
export async function removeDomain(id: number): Promise<void> {
  await api.delete(`/domains/${id}`)
}

/** Which doors are open on a verified domain's server (backend/app/server_doors.py). */
export interface ServerDoors {
  /** Where the file with your code has to be, to show that the server is yours. */
  file: string
  /** Seconds until it may be checked again. */
  again_in: number
  /** Everything that's checked. */
  doors: { number: number; door: string }[]
  should_be_open: number[]
  /** `answered` false: silence, which isn't "all closed". */
  found: { at: string; address: string; answered: boolean; open: number[]; unexpected: number[] } | null
}

export const getServerDoors = (id: number) => api.get<ServerDoors>(`/domains/${id}/doors`).then((answer) => answer.data)

/** "This server is mine." Shown again by the DNS record and the file, before every check. */
export const checkServerDoors = (id: number) =>
  api.post<ServerDoors>(`/domains/${id}/doors`, { this_server_is_mine: true }, { timeout: DOMAIN_CHECK_TIMEOUT_MS }).then((answer) => answer.data)

export const setServerDoors = (id: number, shouldBeOpen: number[]) =>
  api.patch<ServerDoors>(`/domains/${id}/doors`, { should_be_open: shouldBeOpen }).then((answer) => answer.data)

/** Owners only. Looks for this workspace's TXT record at the domain. */
export async function verifyDomain(id: number): Promise<Domain> {
  const response = await api.post<Domain>(`/domains/${id}/verify`, undefined, { timeout: DOMAIN_CHECK_TIMEOUT_MS })
  return response.data
}

/** Owners only, for a verified domain: look at its certificate by itself. */
export async function watchCertificate(id: number, on: boolean): Promise<Domain> {
  const response = await api.put<Domain>(`/domains/${id}/certificate-watch`, { on })
  return response.data
}

/** Owners only. "verified" also checks the fixed list of paths, once an hour at most. */
export async function runDomainCheck(id: number, kind: 'basic' | 'verified'): Promise<DomainScan> {
  const response = await api.post<DomainScan>(`/domains/${id}/scans`, { kind }, { timeout: DOMAIN_CHECK_TIMEOUT_MS })
  return response.data
}

// -----------------------------------------
// Phones and tablets, self-checked (see backend/app/mobile_api.py)
// -----------------------------------------

export type MobileKind = 'iphone' | 'ipad' | 'android'
export type MobileAnswer = 'done' | 'not_yet' | 'not_sure'

export interface MobileCheckDefinition {
  id: string
  title: string
  why: string
  how: string
  /** A failure here leaves the device badly exposed. */
  core: boolean
}

export interface MobileCheck {
  id: number
  checked_at: string
  checked_by: string | null
  os_version: string | null
  done: number
  not_done: number
  answers: Record<string, MobileAnswer>
  /** The details are encrypted and this site can’t open them, so `answers` is empty. */
  unreadable: boolean
}

export interface MobileDevice {
  id: number
  name: string
  kind: MobileKind
  owner_user_id: number | null
  owner_name: string | null
  created_at: string
  latest_check: MobileCheck | null
  /** Last checked over 90 days ago. */
  recheck_due: boolean
  /** Last checked over 180 days ago: no longer counts in the score. */
  stale: boolean
  /** Whether you may check, rename or remove it. */
  can_manage: boolean
}

export async function getMobileDevices(): Promise<MobileDevice[]> {
  const response = await api.get<MobileDevice[]>('/mobile-devices')
  return response.data
}

export async function getMobileChecks(): Promise<Record<MobileKind, MobileCheckDefinition[]>> {
  const response = await api.get<Record<MobileKind, MobileCheckDefinition[]>>('/mobile-devices/checks')
  return response.data
}

/** Leave owner_user_id out to add your own; owners may give someone else's id, or null for nobody. */
export async function addMobileDevice(data: { name: string; kind: MobileKind; owner_user_id?: number | null }): Promise<MobileDevice> {
  const response = await api.post<MobileDevice>('/mobile-devices', data)
  return response.data
}

export async function updateMobileDevice(
  id: number,
  data: { name?: string; owner_user_id?: number | null },
): Promise<MobileDevice> {
  const response = await api.patch<MobileDevice>(`/mobile-devices/${id}`, data)
  return response.data
}

export async function removeMobileDevice(id: number): Promise<void> {
  await api.delete(`/mobile-devices/${id}`)
}

export async function saveMobileCheck(
  id: number,
  answers: Record<string, MobileAnswer>,
  osVersion?: string,
): Promise<MobileDevice> {
  const response = await api.post<MobileDevice>(`/mobile-devices/${id}/checks`, {
    answers,
    ...(osVersion?.trim() ? { os_version: osVersion.trim() } : {}),
  })
  return response.data
}

// -----------------------------------------
// Weekly email summary (see backend/app/email_api.py)
// -----------------------------------------

export interface EmailSettings {
  /** Whether this server can send email at all (set up by whoever runs it). */
  available: boolean
  problem: string | null
  /** Nothing is sent before this person's address is confirmed. */
  confirmed: boolean
  weekly_summary: boolean
  time_zone: string
  last_sent_at: string | null
  last_error: string | null
}

export interface EmailPreview {
  subject: string
  text: string
  html: string
  /** False in a quiet week, when nothing would be sent. */
  would_send: boolean
}

export async function getEmailSettings(): Promise<EmailSettings> {
  const response = await api.get<EmailSettings>('/email/settings')
  return response.data
}

export async function updateEmailSettings(data: { weekly_summary: boolean; time_zone: string }): Promise<EmailSettings> {
  const response = await api.put<EmailSettings>('/email/settings', data)
  return response.data
}

export async function previewEmail(): Promise<EmailPreview> {
  const response = await api.post<EmailPreview>('/email/preview')
  return response.data
}

/** The HTML email on its own page, with a strict policy of its own, for a sandboxed frame. */
export function emailPreviewPageUrl(): string {
  return `${api.defaults.baseURL ?? ''}/email/preview.html?at=${Date.now()}`
}

export async function sendTestEmail(): Promise<void> {
  await api.post('/email/test')
}

export async function unsubscribeEmail(token: string): Promise<void> {
  await api.post('/email/unsubscribe', { token })
}

/** The token in this page's address, if it was opened from an email's unsubscribe link. */
export function unsubscribeTokenFromLocation(): string | null {
  const match = /^#unsubscribe=([^&]+)$/.exec(window.location.hash)
  return match ? decodeURIComponent(match[1]) : null
}

/** This browser's time zone, such as "Europe/London". */
export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

// -----------------------------------------
// Admin (the server's admin only; totals, never records)
// -----------------------------------------

export interface AdminOverview {
  workspaces: number
  personal_workspaces: number
  business_workspaces: number
  accounts: number
  active_accounts: number
  new_accounts_7_days: number
  new_accounts_30_days: number
}

export async function getAdminOverview(): Promise<AdminOverview> {
  const response = await api.get<AdminOverview>('/admin/overview')
  return response.data
}

// -----------------------------------------
// Sign-up links (the admin's, for SIGNUP_MODE=invite; see backend/app/signup_links.py)
// -----------------------------------------

export type SignupLinkStatus = 'unused' | 'used' | 'expired' | 'cancelled'

export interface SignupLink {
  id: number
  label: string | null
  status: SignupLinkStatus
  created_at: string
  expires_at: string
  used_at: string | null
  cancelled_at: string | null
}

export interface SignupLinksPage {
  mode: SignupMode
  /** Why sign-up is closed, if that looks like a mistake. */
  warning: string | null
  links: SignupLink[]
}

export async function getSignupLinks(): Promise<SignupLinksPage> {
  const response = await api.get<SignupLinksPage>('/admin/signup-links')
  return response.data
}

/** A new link. Its token is in this response only. */
export async function createSignupLink(label?: string): Promise<SignupLink & { token: string }> {
  const response = await api.post<SignupLink & { token: string }>('/admin/signup-links', { label })
  return response.data
}

export async function cancelSignupLink(id: number): Promise<void> {
  await api.delete(`/admin/signup-links/${id}`)
}

/** For whoever opens a link: is it still good? Changes nothing. */
export async function checkSignupLink(token: string): Promise<{ expires_at: string }> {
  const response = await api.post<{ expires_at: string }>('/auth/signup-links/check', { token })
  return response.data
}

export function signupLinkUrl(token: string): string {
  return `${window.location.origin}${window.location.pathname}#signup=${encodeURIComponent(token)}`
}

/** The token in this page's address, if it was opened from a sign-up link. */
export function signupTokenFromLocation(): string | null {
  const match = /^#signup=([^&]+)$/.exec(window.location.hash)
  return match ? decodeURIComponent(match[1]) : null
}

// -----------------------------------------
// Feedback ("Send feedback"; read by the server's admin)
// -----------------------------------------

export const FEEDBACK_MAX_LENGTH = 2000

/** The page is a page name. The server also drops anything after "?" or "#". */
export async function sendFeedback(message: string, page: string): Promise<void> {
  await api.post('/feedback', { message, page })
}

export type FeedbackStatus = 'new' | 'read' | 'resolved'

export interface FeedbackItem {
  id: number
  created_at: string
  account_type: string
  page: string
  message: string
  status: FeedbackStatus
  status_changed_at: string | null
  sender_name: string | null
  sender_email: string | null
  workspace_name: string | null
}

export interface FeedbackPage {
  counts: Record<FeedbackStatus, number>
  items: FeedbackItem[]
}

export async function getFeedback(status?: FeedbackStatus): Promise<FeedbackPage> {
  const response = await api.get<FeedbackPage>('/admin/feedback', { params: status ? { status } : {} })
  return response.data
}

export async function markFeedback(id: number, status: FeedbackStatus): Promise<void> {
  await api.patch(`/admin/feedback/${id}`, { status })
}

export async function deleteFeedback(id: number): Promise<void> {
  await api.delete(`/admin/feedback/${id}`)
}

// -----------------------------------------
// Usage counts (no outside trackers; see backend/app/usage.py)
// -----------------------------------------

/** The three events the server can't see for itself. */
export type BrowserUsageEvent = 'guide_started' | 'guide_finished' | 'phone_check_started'

/** Fire and forget: a count that fails to send never gets in anyone's way. */
export function recordUsage(event: BrowserUsageEvent): void {
  api.post('/usage', { event }).catch(() => undefined)
}

/** One more for a page or button, by its name in utils/pageCounts.ts. Fire and forget, too. */
export function sendPageUse(name: string): void {
  api.post('/usage/pages', { name }).catch(() => undefined)
}

export interface PageTimes {
  counting: boolean
  pages: { name: string; this_week: number; last_4_weeks: number }[]
}

/** Owners only. */
export async function getPageTimes(): Promise<PageTimes> {
  return (await api.get<PageTimes>('/usage/pages')).data
}

export interface UsageEventTotals {
  event: string
  total: number
  workspaces: number
  last_7_days: number
  last_30_days: number
  /** Oldest week first, matching week_starts. */
  weekly: number[]
}

export interface UsageSummary {
  week_starts: string[]
  events: UsageEventTotals[]
}

export async function getUsage(): Promise<UsageSummary> {
  const response = await api.get<UsageSummary>('/admin/usage')
  return response.data
}

// -----------------------------------------
// Your data: download it, delete the workspace, or leave it (see backend/app/deletion.py)
// -----------------------------------------

export interface DeletionSummary {
  /** Type this exactly to confirm: the workspace's name, or the default name the app shows. */
  confirm_name: string
  you_are_admin: boolean
  members: { name: string; email: string; role: UserRole }[]
  counts: { key: string; label: string; count: number }[]
}

export async function getDeletionSummary(): Promise<DeletionSummary> {
  const response = await api.get<DeletionSummary>('/workspace/deletion')
  return response.data
}

/** Owners: everything in the workspace, as a JSON file. Named by the person's own date. */
export async function downloadWorkspaceData(password: string, code?: string): Promise<void> {
  saveDownload((await askForFile('/workspace/export', password, code)).data, null, `security-hub-workspace-${todayISO()}.json`)
}

/** Anyone: their own account's data, as a JSON file. */
export async function downloadAccountData(password: string, code?: string): Promise<void> {
  saveDownload((await askForFile('/account/export', password, code)).data, null, `security-hub-account-${todayISO()}.json`)
}

/** Signs the browser out: the server clears the cookie. */
export async function deleteWorkspace(confirmName: string, password: string, code?: string): Promise<void> {
  await api.post('/workspace/delete', { confirm_name: confirmName, password, code: code || null })
}

/** Members only. Deletes their own account; signs the browser out. */
export async function leaveWorkspace(password: string, code?: string): Promise<void> {
  await api.post('/account/leave', { password, code: code || null })
}

// -----------------------------------------
// The public privacy page (see backend/app/privacy.py)
// -----------------------------------------

export interface PrivacyFacts {
  contact_email: string | null
  hosted: boolean
  sign_in_records_days: number
  /** Progress in "I think I got hacked", after the last change. */
  bad_day_days: number
  /** Failed sign-ins with an email that has no account: kept this long, without what was typed. */
  unknown_sign_in_days: number
  session_days: number
  invite_days: number
  signup_link_days: number
  reports_kept_per_computer: number
  checks_kept_per_phone: number
  network_device_days: number
  network_scans_kept: number
  network_score_days: number
  downloads_maker_list: boolean
  downloads_weakness_list: boolean
  backups: {
    built_in: boolean
    daily_kept: number
    manual_kept: number
    before_upgrade_kept: number
    before_restore_kept: number
  }
  email_sending: boolean
  sign_in_location: boolean
  password_breach_check: boolean
  breach_alerts: boolean
}

export async function getPrivacyFacts(): Promise<PrivacyFacts> {
  const response = await api.get<PrivacyFacts>('/privacy')
  return response.data
}

export const PRIVACY_PATH = '/privacy'
export const HELP_PATH = '/help'
export const BAD_DAY_PATH = '/hacked'
export const CHECK_PATH = '/check'
export const TRUST_PATH = '/trust'
/** Only there when the server's owner switched it on (AuthStatus.demo). */
export const DEMO_PATH = '/demo'
