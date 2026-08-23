// Typed API client. Same-origin in production; the Vite dev server proxies /api.
// No API key or credential is ever present in frontend code.

import type {
  AnalysisDetail,
  AnalysisEvent,
  AnalysisSummary,
  AppConfig,
  DocumentSummary,
  Evidence,
  HealthResponse,
  Overview,
  ReportResponse,
  UploadResponse,
} from '@/types'

const BASE = '/api'

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly errorType = 'error',
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, {
      headers: init?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
      ...init,
    })
  } catch (cause) {
    throw new ApiError(
      'Could not reach the server. Is the backend running?',
      0,
      'network_error',
    )
  }

  if (response.status === 204) return undefined as T

  const text = await response.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = null
    }
  }

  if (!response.ok) {
    const detail =
      (payload as { detail?: string } | null)?.detail ??
      `Request failed with status ${response.status}`
    const errorType = (payload as { error_type?: string } | null)?.error_type ?? 'error'
    throw new ApiError(detail, response.status, errorType)
  }

  return payload as T
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  config: () => request<AppConfig>('/config'),
  overview: () => request<Overview>('/overview'),

  listDocuments: () =>
    request<{ documents: DocumentSummary[]; count: number }>('/documents'),
  getDocument: (id: string) => request<DocumentSummary>(`/documents/${id}`),
  deleteDocument: (id: string) =>
    request<void>(`/documents/${id}`, { method: 'DELETE' }),

  uploadDocument: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<UploadResponse>('/documents/upload', { method: 'POST', body: form })
  },

  createAnalysis: (changeDescription: string, documentIds?: string[]) =>
    request<AnalysisSummary>('/analyses', {
      method: 'POST',
      body: JSON.stringify({
        change_description: changeDescription,
        document_ids: documentIds && documentIds.length > 0 ? documentIds : null,
      }),
    }),

  listAnalyses: () =>
    request<{ analyses: AnalysisSummary[]; count: number }>('/analyses'),
  getAnalysis: (id: string) => request<AnalysisDetail>(`/analyses/${id}`),
  getEvents: (id: string) =>
    request<{ events: AnalysisEvent[]; count: number; analysis_status: string }>(
      `/analyses/${id}/events`,
    ),
  getEvidence: (id: string) =>
    request<{ evidence: Evidence[]; count: number; resolved_count: number }>(
      `/analyses/${id}/evidence`,
    ),
  getReport: (id: string) => request<ReportResponse>(`/analyses/${id}/report`),

  streamUrl: (id: string) => `${BASE}/analyses/${id}/stream`,
}
