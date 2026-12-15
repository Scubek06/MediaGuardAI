export type HealthStatus = 'healthy' | 'degraded' | 'unhealthy'
export type UserRole = 'rights_officer' | 'producer' | 'audience_analyst' | 'admin'

export interface SubsystemStatus {
  name: string
  status: 'healthy' | 'degraded' | 'unconfigured' | 'unavailable'
  detail?: string | null
}

export interface ProviderStatusSnapshot {
  name: string
  capability: string
  model: string
  host: string
  enabled: boolean
  configured: boolean
  allows_confidential: boolean
  cost_tier: string
  circuit_open: boolean
  cooldown_remaining_seconds: number
  forced: boolean
  requests_today: number
  tokens_today: number
  audio_seconds_today: number
  neurons_today: number
  remaining_requests_estimate: number | null
  last_error: string | null
}

export interface CapabilityHealth {
  capability: string
  active_provider: string | null
  degraded: boolean
  providers: ProviderStatusSnapshot[]
}

export interface SystemHealth {
  status: HealthStatus
  app_name: string
  version: string
  environment: string
  api_prefix: string
  degraded_mode: boolean
  timestamp: string
  request_id: string
  decision_support_notice: string
  subsystems: SubsystemStatus[]
  capabilities?: CapabilityHealth[]
}

export interface UserProfile {
  id: string
  email: string
  full_name: string
  role: UserRole
  is_active: boolean
  created_at: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in_seconds: number
  user: UserProfile
}

export interface ProjectSummary {
  id: string
  name: string
  description: string | null
  owner_id: string
  status: string
  created_at: string
  updated_at: string
  media_count: number
  contract_count: number
  open_flags_count: number
  clearance_status: string
  audience_summary: {
    dataset_size: number
    sentiment_distribution: Record<string, number>
    top_topics: string[]
    degraded: boolean
  } | null
}

export interface MediaAsset {
  id: string
  project_id: string
  filename: string
  file_type: string
  mime_type: string
  file_path: string
  source_url: string | null
  checksum_sha256: string
  file_size_bytes: number
  confidential: boolean
  status: string
  technical_metadata: Record<string, unknown>
  content_profile: {
    summary?: string
    scene_count?: number
    transcript_segments_count?: number
    detected_elements?: Array<{
      asset_id: string
      asset_type: string
      timestamp_range?: string
      description: string
      source_module: string
      confidence: number
      similarity_matches?: Array<{
        reference_asset_id: string
        score: number
        method: string
        indicator_only: boolean
        disclaimer: string
      }>
    }>
  }
  project_metadata: {
    title?: string
    producer?: string
    territories?: string[]
    platforms?: string[]
    release_date?: string | null
    intended_use_period?: string | null
    intended_use?: {
      commercial?: boolean
      modification_planned?: boolean
      distribution_channels?: string[]
    }
  }
  transcripts: Array<{
    id: string
    segment_index: number
    start_seconds: number
    end_seconds: number
    text: string
    language?: string | null
    provider: string
    model: string
    degraded: boolean
  }>
  scenes: Array<{
    id: string
    scene_index: number
    start_seconds: number
    end_seconds: number
    frame_path?: string | null
    ocr_text?: string | null
  }>
  similarity_matches: Array<{
    id: string
    reference_asset_id: string
    score: number
    method: string
    timestamp_range?: string | null
    indicator_only: boolean
    disclaimer: string
  }>
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
    confidence_note?: string | null
  }
  created_at: string
}

export interface ReferenceAsset {
  id: string
  project_id: string
  name: string
  asset_type: string
  file_path: string
  perceptual_hash: string | null
  audio_fingerprint: string | null
  created_at: string
}

export interface ContractClause {
  clause_id: string
  document_id: string
  clause_type: string
  clause_text: string
  parties: string[]
  owner: string | null
  licence_type: string | null
  territory: string | null
  duration: string | null
  start_date: string | null
  end_date: string | null
  exclusivity: string | null
  permitted_media: string[]
  commercial_rights: boolean | null
  modification_rights: boolean | null
  restrictions: string | null
  source_page: number
  text_span: string
  extraction_confidence: number
  review_status: 'extracted' | 'confirmed' | 'corrected'
  provider: string
  model: string
  degraded: boolean
}

export interface ContractRecord {
  id: string
  project_id: string
  title: string
  filename: string
  document_type: string
  extraction_method: string | null
  page_count: number
  confidential: boolean
  status: string
  extracted_text_preview: string
  clauses: ContractClause[]
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface VerificationFlag {
  flag_id: string
  request_id: string
  asset_id: string
  clause_ids: string[]
  flag_type: string
  severity: string
  evidence: {
    document_id?: string | null
    page?: number | null
    span?: string | null
    media_timestamp?: string | null
  }
  explanation: string
  confidence_note?: string | null
  status: 'open' | 'confirmed' | 'dismissed'
  reviewer?: string | null
  decision_note?: string | null
  decision_time?: string | null
  provider: string
  model: string
  degraded: boolean
}

export interface VerificationResult {
  request_id: string
  project_id: string
  asset_id: string
  overall_status: string
  explanation: string
  confidence: number
  decision_support_notice: string
  flags: VerificationFlag[]
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface AudienceInsight {
  content_id: string
  insight_id: string
  project_id: string
  platform: string
  external_content_id: string
  title: string | null
  source: string
  period: string
  dataset_size: number
  sentiment_distribution: Record<string, number>
  topics: string[]
  aspects: Array<{ aspect?: string; sentiment?: string; mention_count?: number }>
  trend: Array<{ date: string; positive: number; neutral: number; negative: number }>
  complaints: string[]
  suggestions: string[]
  sample_comment_ids: string[]
  language_mix: Record<string, number>
  summary: string | null
  limitations: string | null
  comments_preview: Array<{
    id: string
    text: string
    language: string
    sentiment: string
    sentiment_score: number
    likes: number
    is_spam: boolean
    is_duplicate: boolean
    source: string
  }>
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface RagChatResult {
  project_id: string
  query: string
  answer: string
  insufficient_evidence: boolean
  cited_sources: Array<{
    chunk_id: string
    source_type: string
    source_id: string
    text: string
    score: number
    embedding_model: string
    embedding_host: string
  }>
  recommendations: Array<{
    recommendation_id: string
    text: string
    supporting_evidence_ids: string[]
    insufficient_evidence: boolean
  }>
  retrieval_audit: {
    embedding_model: string
    embedding_host: string
    degraded: boolean
  }
  generation_audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
}

export interface KBChunkItem {
  id: string
  source_type: string
  source_id: string
  document_type: string | null
  chunk_index: number
  text: string
  embedding_model: string
  embedding_host: string
  embedded_at: string
}

export interface ReportItem {
  id: string
  project_id: string
  report_type: string
  format: string
  title: string
  file_path: string
  download_url: string
  summary_json: Record<string, unknown>
  audit: {
    provider: string
    model: string
    host: string
    degraded: boolean
  }
  created_at: string
}

export interface ProjectHistory {
  project_id: string
  tasks: Array<{
    id: string
    task_type: string
    status: string
    progress: number
    status_message: string | null
    created_at: string
  }>
  verifications: Array<{
    id: string
    request_id: string
    overall_status: string
    provider: string
    model: string
    degraded: boolean
    created_at: string
  }>
  audience_insights: Array<{
    id: string
    content_id: string
    dataset_size: number
    sentiment_distribution: Record<string, number>
    degraded: boolean
    created_at: string
  }>
  reports: Array<{
    id: string
    title: string
    report_type: string
    format: string
    created_at: string
  }>
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api'
const TOKEN_STORAGE_KEY = 'mediaguard_access_token'

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY)
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
  }
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(init.headers)
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const errBody = (await response.json()) as {
        error?: { message?: string }
        detail?: string
      }
      message = errBody.error?.message ?? errBody.detail ?? message
    } catch {
      // keep default status error message
    }
    throw new Error(message)
  }
  return (await response.json()) as T
}

export async function getSystemHealth(signal?: AbortSignal): Promise<SystemHealth> {
  const response = await fetch(`${API_BASE_URL}/system/health`, { signal })
  if (!response.ok) throw new Error(`Health request failed with status ${response.status}`)
  return (await response.json()) as SystemHealth
}

export async function registerUser(payload: {
  email: string
  password: string
  full_name: string
  role: UserRole
}): Promise<TokenResponse> {
  const res = await apiRequest<TokenResponse>('/auth/register', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  setStoredToken(res.access_token)
  return res
}

export async function loginUser(payload: { email: string; password: string }): Promise<TokenResponse> {
  const res = await apiRequest<TokenResponse>('/auth/login', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  setStoredToken(res.access_token)
  return res
}

export async function getMe(): Promise<UserProfile> {
  return apiRequest<UserProfile>('/auth/me')
}

export async function listProjects(): Promise<{ items: ProjectSummary[]; total: number }> {
  return apiRequest<{ items: ProjectSummary[]; total: number }>('/projects?limit=50&offset=0')
}

export async function createProject(payload: {
  name: string
  description?: string
}): Promise<ProjectSummary> {
  return apiRequest<ProjectSummary>('/projects', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function getProjectHistory(projectId: string): Promise<ProjectHistory> {
  return apiRequest<ProjectHistory>(`/projects/${projectId}/history`)
}

export async function uploadMedia(formData: FormData): Promise<MediaAsset> {
  return apiRequest<MediaAsset>('/media/upload', { method: 'POST', body: formData })
}

export async function listMedia(projectId: string): Promise<MediaAsset[]> {
  return apiRequest<MediaAsset[]>(`/media?project_id=${encodeURIComponent(projectId)}`)
}

export async function processMedia(assetId: string): Promise<MediaAsset> {
  return apiRequest<MediaAsset>(`/media/${assetId}/process`, { method: 'POST' })
}

export async function uploadReferenceAsset(formData: FormData): Promise<ReferenceAsset> {
  return apiRequest<ReferenceAsset>('/reference-assets', { method: 'POST', body: formData })
}

export async function listReferenceAssets(projectId: string): Promise<ReferenceAsset[]> {
  return apiRequest<ReferenceAsset[]>(`/reference-assets?project_id=${encodeURIComponent(projectId)}`)
}

export async function uploadContract(formData: FormData): Promise<ContractRecord> {
  return apiRequest<ContractRecord>('/contracts/upload', { method: 'POST', body: formData })
}

export async function listContracts(projectId: string): Promise<ContractRecord[]> {
  return apiRequest<ContractRecord[]>(`/contracts?project_id=${encodeURIComponent(projectId)}`)
}

export async function analyzeContract(contractId: string): Promise<ContractRecord> {
  return apiRequest<ContractRecord>(`/contracts/${contractId}/analyze`, { method: 'POST' })
}

export async function confirmContract(
  contractId: string,
  payload: {
    clauses: Array<{
      clause_id: string
      review_status: 'confirmed' | 'corrected'
      territory?: string | null
      commercial_rights?: boolean | null
      modification_rights?: boolean | null
      text_span?: string | null
    }>
    confirm_all_remaining: boolean
  },
): Promise<ContractRecord> {
  return apiRequest<ContractRecord>(`/contracts/${contractId}/confirm`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function verifyRights(payload: {
  project_id: string
  asset_id: string
  territories: string[]
  platforms: string[]
  publication_date?: string | null
  commercial: boolean
  modification_planned: boolean
  distribution_channels: string[]
}): Promise<VerificationResult> {
  return apiRequest<VerificationResult>('/rights/verify', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listVerifications(projectId: string): Promise<VerificationResult[]> {
  return apiRequest<VerificationResult[]>(`/rights?project_id=${encodeURIComponent(projectId)}`)
}

export async function submitFlagDecision(
  requestId: string,
  payload: { conflict_id: string; decision: 'confirmed' | 'dismissed'; note?: string },
): Promise<VerificationResult> {
  return apiRequest<VerificationResult>(`/rights/${requestId}/decision`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function analyzeAudienceFile(formData: FormData): Promise<AudienceInsight> {
  return apiRequest<AudienceInsight>('/audience/analyze', { method: 'POST', body: formData })
}

export async function analyzeAudienceJson(payload: {
  project_id: string
  title?: string
  source: 'youtube' | 'inline'
  youtube_url_or_id?: string
  comments?: Array<{ id?: string; text: string; likes?: number; timestamp?: string }>
}): Promise<AudienceInsight> {
  return apiRequest<AudienceInsight>('/audience/analyze', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listAudienceInsights(projectId: string): Promise<AudienceInsight[]> {
  return apiRequest<AudienceInsight[]>(`/audience?project_id=${encodeURIComponent(projectId)}`)
}

export async function askRagChat(payload: {
  project_id: string
  query: string
  top_k?: number
  source_type?: string
  confidential?: boolean
}): Promise<RagChatResult> {
  return apiRequest<RagChatResult>('/ai/chat', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listKbChunks(projectId: string): Promise<KBChunkItem[]> {
  return apiRequest<KBChunkItem[]>(`/kb/chunks?project_id=${encodeURIComponent(projectId)}`)
}

export async function generateReport(payload: {
  project_id: string
  report_type: 'rights' | 'audience' | 'combined'
  format: 'pdf' | 'docx'
  title?: string
}): Promise<ReportItem> {
  return apiRequest<ReportItem>('/reports/generate', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listReports(projectId: string): Promise<ReportItem[]> {
  return apiRequest<ReportItem[]>(`/reports?project_id=${encodeURIComponent(projectId)}`)
}

export async function downloadReportFile(reportId: string, filename: string): Promise<void> {
  const token = getStoredToken()
  const headers = new Headers()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const resp = await fetch(`${API_BASE_URL}/reports/${reportId}/download`, { headers })
  if (!resp.ok) throw new Error(`Download failed (${resp.status})`)
  const blob = await resp.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export async function getAdminProviders(): Promise<{
  embedding_policy: Record<string, unknown>
  capabilities: CapabilityHealth[]
}> {
  return apiRequest('/admin/providers')
}

export async function probeAdminProviders(): Promise<{
  results: Array<{
    capability: string
    provider: string
    model: string
    healthy: boolean
    detail: string
  }>
}> {
  return apiRequest('/admin/providers/probe', { method: 'POST' })
}

export async function overrideAdminProvider(
  capability: string,
  payload: {
    disable_providers?: string[]
    enable_providers?: string[]
    force_provider?: string | null
    clear_force?: boolean
    reset_circuits?: boolean
  },
): Promise<unknown> {
  return apiRequest(`/admin/providers/${encodeURIComponent(capability)}/override`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function listAdminUsers(): Promise<{ items: UserProfile[]; total: number }> {
  return apiRequest('/admin/users')
}

export async function updateAdminUser(
  userId: string,
  payload: { role?: UserRole; is_active?: boolean },
): Promise<UserProfile> {
  return apiRequest(`/admin/users/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}
