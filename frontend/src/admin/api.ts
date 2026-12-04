import { apiRequest } from '../shared/http/client'
import type {
  AdminAgent, AdminPage, AdminRole, AdminUser, AdminUserProfile, AuditEvent, Invocation,
  MonitoringOverview, SyncBatch, SyncDecisions, SyncItem, SyncSource,
} from './features/types'

const root = '/api/v1/admin'
const id = encodeURIComponent
const json = (method: string, value: unknown) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) })
const request = <T>(path: string, init: RequestInit = {}, mode: 'json' | 'empty' | 'blob' = 'json') =>
  apiRequest<T>(root + path, init, mode, 'admin')

function pagePath(path: string, filters: Record<string, string> = {}, cursor?: string) {
  const parameters = new URLSearchParams({ limit: '20' })
  for (const [key, value] of Object.entries(filters)) if (value.trim()) parameters.set(key, value.trim())
  if (cursor) parameters.set('cursor', cursor)
  return path + '?' + parameters.toString()
}

export const getOverview = (filters: Record<string, string> = {}, signal?: AbortSignal) =>
  request<MonitoringOverview>('/monitoring/overview?' + new URLSearchParams(filters).toString(), { signal })
export const listInvocations = (filters: Record<string, string>, cursor?: string, signal?: AbortSignal) =>
  request<AdminPage<Invocation>>(pagePath('/monitoring/invocations', filters, cursor), { signal })
export const getInvocation = (invocationId: string, signal?: AbortSignal) =>
  request<Invocation>('/monitoring/invocations/' + id(invocationId), { signal })
export const listAdminAgents = (signal?: AbortSignal) => request<AdminAgent[]>('/agents', { signal })
export const setAgentEnabled = (agentId: string, enabled: boolean, signal?: AbortSignal) =>
  request<AdminAgent>('/agents/' + id(agentId), { ...json('PATCH', { enabled }), signal })

export const listUsers = (filters: Record<string, string> = {}, cursor?: string, signal?: AbortSignal) =>
  request<AdminPage<AdminUser>>(pagePath('/users', filters, cursor), { signal })
export const getUserProfile = (userId: string, signal?: AbortSignal) => request<AdminUserProfile>('/users/' + id(userId), { signal })
export const getUserAvatar = (userId: string, signal?: AbortSignal) => request<Blob>('/users/' + id(userId) + '/avatar', { signal }, 'blob')
export const createUser = (input: { username: string; display_name: string; temporary_password: string }, signal?: AbortSignal) =>
  request<AdminUser>('/users', { ...json('POST', input), signal })
export const setUserStatus = (userId: string, status: 'active' | 'disabled') =>
  request<AdminUser>('/users/' + id(userId), json('PATCH', { status }))
export const resetUserPassword = (userId: string, temporary_password: string, signal?: AbortSignal) =>
  request<void>('/users/' + id(userId) + '/password-reset', { ...json('POST', { temporary_password }), signal }, 'empty')
export const setUserRoles = (userId: string, role_ids: string[], signal?: AbortSignal) =>
  request<AdminUser>('/users/' + id(userId) + '/roles', { ...json('PUT', { role_ids }), signal })

interface RoleInput { name: string; permissions: string[] }
export const listRoles = (signal?: AbortSignal) => request<{ items: AdminRole[] }>('/roles', { signal })
export const createRole = (input: RoleInput, signal?: AbortSignal) => request<AdminRole>('/roles', { ...json('POST', input), signal })
export const updateRole = (roleId: string, input: RoleInput, signal?: AbortSignal) =>
  request<AdminRole>('/roles/' + id(roleId), { ...json('PATCH', input), signal })
export const listAuditEvents = (filters: Record<string, string>, cursor?: string, signal?: AbortSignal) =>
  request<AdminPage<AuditEvent>>(pagePath('/audit-events', filters, cursor), { signal })

const sync = '/user-sync'
export const getSyncSource = (signal?: AbortSignal) => request<SyncSource>(sync + '/source', { signal })
export const listSyncBatches = (cursor?: string, signal?: AbortSignal) =>
  request<AdminPage<SyncBatch>>(pagePath(sync + '/batches', {}, cursor), { signal })
export const createSyncBatch = (signal?: AbortSignal) => request<SyncBatch>(sync + '/batches', { method: 'POST', signal })
export const getSyncBatch = (batchId: string, signal?: AbortSignal) => request<SyncBatch>(sync + '/batches/' + id(batchId), { signal })
export const listSyncItems = (batchId: string, cursor?: string, signal?: AbortSignal) =>
  request<AdminPage<SyncItem>>(pagePath(sync + '/batches/' + id(batchId) + '/items', {}, cursor), { signal })
export const applySyncBatch = (batchId: string, decisions: SyncDecisions, signal?: AbortSignal) =>
  request<SyncBatch>(sync + '/batches/' + id(batchId) + '/apply', { ...json('POST', decisions), signal })
