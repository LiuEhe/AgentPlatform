import type { UserProfile, UserView } from '../../shared/identity/types'

export interface AdminUser extends UserView {
  role_ids: string[]
  source_key: string | null
}
export type AdminUserProfile = UserProfile & Pick<AdminUser, 'role_ids' | 'source_key'>
export interface AdminRole { role_id: string; name: string; protected: boolean; permissions: string[] }
export interface AdminAgent { agent_id: string; name: string; description: string; enabled: boolean; updated_at: string; registered: boolean | null }
export interface AdminPage<T> { items: T[]; next_cursor: string | null }

export const invocationStatuses = {
  running: '运行中', succeeded: '成功', failed: '失败', cancelled: '已取消', interrupted: '已中断',
} as const
export const invocationEntries = { conversation: '会话', review: '独立审核', child: '子调用' } as const
export type InvocationStatus = keyof typeof invocationStatuses
export type InvocationEntry = keyof typeof invocationEntries
export interface Invocation {
  invocation_id: string
  parent_invocation_id: string | null
  session_id: string | null
  run_id: string | null
  request_id: string | null
  trace_id: string | null
  agent_id: string
  model_id: string | null
  entry: InvocationEntry
  status: InvocationStatus
  error_code: string | null
  started_at: string
  finished_at: string | null
  duration_ms: number | null
}
export interface MonitoringOverview extends Record<InvocationStatus, number> {
  observer_configured: boolean
  total: number
  root_count: number
  child_count: number
  success_rate: number | null
  p95_duration_ms: number | null
  errors: { error_code: string; count: number }[]
  timeline: { started_at: string; succeeded: number; failed: number; cancelled: number; interrupted: number }[]
}
export interface AuditEvent {
  event_id: string
  occurred_at: string
  actor_user_id: string
  action: string
  target_type: string
  target_id: string
  request_id: string | null
  changes: Record<string, unknown>
}

export const syncActions = { create: '新增', update: '更新', disable: '停用', conflict: '冲突', missing: '目录缺失' } as const
export const syncStatuses = { preview: '待应用', failed: '失败', applied: '已应用' } as const
export type SyncAction = keyof typeof syncActions
export type SyncStatus = keyof typeof syncStatuses
export interface SyncSource { configured: boolean; source_key: string | null }
export interface SyncBatch {
  batch_id: string
  source_key: string
  status: SyncStatus
  counts: Record<SyncAction, number>
  created_at: string
  applied_at: string | null
  error_code: string | null
}
export interface SyncItem {
  item_id: string
  action: SyncAction
  external_id: string
  username: string | null
  display_name: string | null
  email: string | null
  user_id: string | null
  candidates: { user_id: string; username: string; display_name: string }[]
  applied: boolean
}
export interface SyncDecisions {
  confirmed_disable_item_ids: string[]
  bindings: { item_id: string; user_id: string }[]
}
