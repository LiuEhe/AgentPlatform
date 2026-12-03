import type { RouteRecordRaw } from 'vue-router'

export const adminRoute: RouteRecordRaw = {
      path: '/admin', name: 'admin', component: () => import('../views/admin/AdminLayout.vue'), meta: { private: true, admin: true },
      children: [
        { path: 'overview', name: 'admin-overview', component: () => import('../views/admin/AdminOverviewView.vue'), meta: { permission: 'monitoring.read' } },
        { path: 'invocations', name: 'admin-invocations', component: () => import('../views/admin/AdminInvocationsView.vue'), meta: { permission: 'monitoring.read' } },
        { path: 'invocations/:id', name: 'admin-invocation', component: () => import('../views/admin/AdminInvocationView.vue'), meta: { permission: 'monitoring.read' } },
        { path: 'agents', name: 'admin-agents', component: () => import('../views/admin/AdminAgentsView.vue'), meta: { permission: 'agents.read' } },
        { path: 'users', name: 'admin-users', component: () => import('../views/admin/AdminUsersView.vue'), meta: { permission: 'users.read' } },
        { path: 'sync', name: 'admin-sync', component: () => import('../views/admin/AdminSyncView.vue'), meta: { permission: 'sync.read' } },
        { path: 'sync/:id', name: 'admin-sync-batch', component: () => import('../views/admin/AdminSyncBatchView.vue'), meta: { permission: 'sync.read' } },
        { path: 'roles', name: 'admin-roles', component: () => import('../views/admin/AdminRolesView.vue'), meta: { permission: 'roles.manage' } },
        { path: 'audit', name: 'admin-audit', component: () => import('../views/admin/AdminAuditView.vue'), meta: { permission: 'audit.read' } },
      ],
    }
