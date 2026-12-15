import { apiRequest } from '../../../shared/http/client'
import type { RunView } from '../conversation-assistant/types'
import type { AnalysisEdit, Detail, DetailKind, CaseView, FieldEdit, Intake, Material, Preview, Report, ReportKind, Variant } from './types'

const root = '/api/v1/due-diligence/cases'
const item = (id: string) => root + '/' + encodeURIComponent(id)
const material = (id: string, mid: string) => item(id) + '/materials/' + encodeURIComponent(mid)
function json<T>(url: string, method: string, body: unknown, signal: AbortSignal) {
  return apiRequest<T>(url, { method, signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}
export const listCases = (cursor: string | null, signal: AbortSignal) =>
  apiRequest<{ cases: CaseView[]; next_cursor: string | null }>(root + (cursor ? '?' + new URLSearchParams({ cursor }) : ''), { signal })
export const getCase = (id: string, signal: AbortSignal) => apiRequest<CaseView>(item(id), { signal })
export const createCase = (intake: Intake, client_request_id: string, signal: AbortSignal) =>
  json<CaseView>(root, 'POST', { ...intake, client_request_id }, signal)
export const updateCase = (c: CaseView, intake: Intake, signal: AbortSignal) =>
  json<CaseView>(item(c.id), 'PATCH', { ...intake, revision: c.revision }, signal)
export function uploadMaterial(id: string, file: File, replaces: string | undefined, signal: AbortSignal, typeId?: string) {
  const body = new FormData()
  body.set('file', file)
  if (replaces) body.set('replaces_material_id', replaces)
  if (typeId) body.set('type_id', typeId)
  return apiRequest<Material>(item(id) + '/materials', { method: 'POST', body, signal })
}
export const updateMaterial = (c: CaseView, id: string, update: { included: boolean } | { type_id: string }, signal: AbortSignal) =>
  json<Material>(material(c.id, id), 'PATCH', { revision: c.revision, ...update }, signal)
export const previewMaterial = (id: string, mid: string, signal: AbortSignal) => apiRequest<Preview>(material(id, mid) + '/preview', { signal })
export const original = (id: string, mid: string, signal: AbortSignal) => apiRequest<Blob>(material(id, mid) + '/original', { signal }, 'blob')
export type Action = 'recognize' | 'retry' | 'reassess'
export const runCase = (c: CaseView, action: Action, material_ids: string[], client_request_id: string, signal: AbortSignal, model_id?: string) =>
  json<RunView>(item(c.id) + '/runs', 'POST', { revision: c.revision, action, client_request_id, model_id, ...(action === 'retry' ? { material_ids } : {}) }, signal)
export const reviewCase = (c: CaseView, fields: FieldEdit[], signal: AbortSignal) =>
  json<CaseView>(item(c.id) + '/review', 'PATCH', { revision: c.revision, fields }, signal)
export const editAnalysis = (c: CaseView, change: AnalysisEdit, signal: AbortSignal) =>
  json<CaseView>(item(c.id) + '/analysis', 'PATCH', { revision: c.revision, ...change }, signal)
export const details = (c: CaseView, kind: DetailKind, offset: number, signal: AbortSignal) =>
  apiRequest<{ items: Detail[]; more: boolean; revision: number }>(item(c.id) + '/details/' + kind + '?' + new URLSearchParams({ revision: String(c.revision), offset: String(offset) }), { signal })
export const confirmReport = (c: CaseView, kind: ReportKind, client_request_id: string, signal: AbortSignal) =>
  json<Report>(item(c.id) + '/reports', 'POST', { revision: c.revision, client_request_id, kind, reviewed: true }, signal)
export const downloadReport = (id: string, version: number, variant: Variant, signal: AbortSignal) =>
  apiRequest<Blob>(item(id) + '/reports/' + version + '/' + variant, { signal }, 'blob')
