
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
