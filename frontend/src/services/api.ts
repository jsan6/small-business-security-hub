
import axios from 'axios'

export const api = axios.create({
  baseURL: 'http://127.0.0.1:8000',
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 10000,
})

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
