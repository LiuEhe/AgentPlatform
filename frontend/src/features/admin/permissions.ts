import { Activity, Bot, History, LayoutDashboard, RefreshCw, Shield, UsersRound } from '@lucide/vue'

export const permissionLabels = {
  'monitoring.read': '查看运行监控',
  'agents.read': '查看智能体状态',
  'agents.manage': '管理智能体状态',
  'users.read': '查看用户',
  'users.manage': '管理用户',
  'sync.read': '查看目录同步',
  'sync.manage': '执行目录同步',
  'roles.manage': '管理和分配角色',
  'audit.read': '查看审计日志',
} as const

export type AdminPermission = keyof typeof permissionLabels

const impliedPermissions: Partial<Record<AdminPermission, AdminPermission>> = {
  'agents.read': 'agents.manage',
  'users.read': 'users.manage',
  'sync.read': 'sync.manage',
}

export function hasPermission(grants: readonly string[], permission: AdminPermission) {
  const impliedBy = impliedPermissions[permission]
  return grants.includes(permission) || (impliedBy !== undefined && grants.includes(impliedBy))
}

export const adminSections = [
  { path: '/admin/overview', name: 'admin-overview', label: '运行概览', permission: 'monitoring.read', icon: LayoutDashboard },
  { path: '/admin/invocations', name: 'admin-invocations', label: '调用记录', permission: 'monitoring.read', icon: Activity },
  { path: '/admin/agents', name: 'admin-agents', label: '智能体管理', permission: 'agents.read', icon: Bot },
  { path: '/admin/users', name: 'admin-users', label: '用户管理', permission: 'users.read', icon: UsersRound },
  { path: '/admin/sync', name: 'admin-sync', label: '目录同步', permission: 'sync.read', icon: RefreshCw },
  { path: '/admin/roles', name: 'admin-roles', label: '角色管理', permission: 'roles.manage', icon: Shield },
  { path: '/admin/audit', name: 'admin-audit', label: '审计日志', permission: 'audit.read', icon: History },
] as const

export function firstAdminPath(grants: readonly string[]) {
  return adminSections.find(item => hasPermission(grants, item.permission))?.path
}
