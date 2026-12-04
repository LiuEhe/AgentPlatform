import type { RouteRecordRaw } from 'vue-router'

export const adminRoute: RouteRecordRaw = {
      path: '/admin', name: 'admin', component: () => import('./views/AdminLayout.vue'), meta: { private: true, admin: true },
      children: [
        { path: 'overview', name: 'admin-overview', component: () => import('./views/AdminOverviewView.vue'), meta: { permission: 'monitoring.read' } },
        { path: 'invocations', name: 'admin-invocations', component: () => import('./views/AdminInvocationsView.vue'), meta: { permission: 'monitoring.read' } },
        { path: 'invocations/:id', name: 'admin-invocation', component: () => import('./views/AdminInvocationView.vue'), meta: { permission: 'monitoring.read' } },
        { path: 'agents', name: 'admin-agents', component: () => import('./views/AdminAgentsView.vue'), meta: { permission: 'agents.read' } },
        { path: 'users', name: 'admin-users', component: () => import('./views/AdminUsersView.vue'), meta: { permission: 'users.read' } },
        { path: 'sync', name: 'admin-sync', component: () => import('./views/AdminSyncView.vue'), meta: { permission: 'sync.read' } },
        { path: 'sync/:id', name: 'admin-sync-batch', component: () => import('./views/AdminSyncBatchView.vue'), meta: { permission: 'sync.read' } },
        { path: 'roles', name: 'admin-roles', component: () => import('./views/AdminRolesView.vue'), meta: { permission: 'roles.manage' } },
        { path: 'audit', name: 'admin-audit', component: () => import('./views/AdminAuditView.vue'), meta: { permission: 'audit.read' } },
      ],
    }
