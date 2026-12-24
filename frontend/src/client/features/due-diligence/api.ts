import { apiRequest } from '../../../shared/http/client'
import type { RunView } from '../conversation-assistant/types'
import type { Changes, CaseView, Intake, Material, Preview } from './types'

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
export type Action = 'recognize' | 'retry' | 'analyze'
export const runCase = (c: CaseView, action: Action, material_ids: string[], client_request_id: string, signal: AbortSignal, model_id?: string) =>
  json<RunView>(item(c.id) + '/runs', 'POST', { revision: c.revision, action, client_request_id, model_id, ...(action === 'retry' ? { material_ids } : {}) }, signal)
export const saveDraft = (c: CaseView, changes: Changes, signal: AbortSignal, review?: import('./types').ReviewPatch) =>
  json<Omit<CaseView, 'layout'>>(item(c.id) + '/draft', 'PATCH', { revision: c.revision, changes, ...review }, signal)
export const businessPage = <T,>(c: CaseView, filters: object, signal: AbortSignal) =>
  json<{ items: T[]; revision: number; page: number; total: number; size: number }>(item(c.id) + '/review-items', 'POST', { ...filters, revision: c.revision }, signal)
export const creditPage = (c: CaseView, filters: object, signal: AbortSignal) =>
  json<{items: import('./credit-report/types').Row[]; revision:number;total:number}>(item(c.id)+'/review-items','POST',{...filters,revision:c.revision},signal)
export const transactionPage = (c: CaseView, page: number, filters: Record<string,string>, signal: AbortSignal) =>
  json<import('./bank-flow/types').TransactionPage>(item(c.id) + '/review-items', 'POST', { ...filters, kind: 'transactions', page, revision: c.revision }, signal)
export function taxPage(c: CaseView, kind: string, page: number, selection: import('./tax/types').Selection | null, signal: AbortSignal) {
  const params = new URLSearchParams({ revision: String(c.revision), kind, page: String(page) })
  if (selection) params.set('selection', JSON.stringify(selection))
  return apiRequest<import('./tax/types').TaxPage>(item(c.id) + '/review-items?' + params, { signal })
}
export const downloadReport = (c: CaseView, signal: AbortSignal) =>
  apiRequest<Blob>(item(c.id) + '/reports', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ revision: c.revision, client_request_id: crypto.randomUUID() }),
  }, 'blob')
