import { createRouter, createWebHistory } from 'vue-router'
import { adminRoute } from './adminRoutes'
import AgentHomeView from '../views/AgentHomeView.vue'
import AgentPlazaView from '../views/AgentPlazaView.vue'
import AgentWorkbenchView from '../views/AgentWorkbenchView.vue'
import AgentFlowView from '../views/AgentFlowView.vue'
import AgentConversationView from '../views/AgentConversationView.vue'
import LoginView from '../views/LoginView.vue'
import RegisterView from '../views/RegisterView.vue'
import AccountView from '../views/AccountView.vue'
import PasswordView from '../views/PasswordView.vue'
import type { AuthController } from '../features/auth/types'
import { firstAdminPath, hasPermission, type AdminPermission } from '../features/admin/permissions'
import { AML_CONVERSATION_WORKSPACE, DEFAULT_CONVERSATION_WORKSPACE } from '../features/conversation-assistant/types'
import type { ConversationWorkspaceId } from '../features/conversation-assistant/types'

declare module 'vue-router' {
  interface RouteMeta {
    conversationWorkspace?: ConversationWorkspaceId
    permission?: AdminPermission
  }
}

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: LoginView },
    { path: '/register', name: 'register', component: RegisterView },
    { path: '/account', name: 'account', component: AccountView, meta: { private: true } },
    { path: '/account/password', name: 'password', component: PasswordView, meta: { private: true } },
    adminRoute,
    {
      path: '/',
      name: 'agent-home',
      component: AgentHomeView,
    },
    {
      path: '/agents',
      name: 'agent-plaza',
      component: AgentPlazaView,
    },
    {
      path: '/agents/conversation-assistant',
      name: 'agent-conversation',
      meta: { private: true, conversationWorkspace: DEFAULT_CONVERSATION_WORKSPACE },
      props: { workspaceId: DEFAULT_CONVERSATION_WORKSPACE },
      component: AgentConversationView,
    },
    {
      path: '/agents/due-diligence',
      name: 'agent-due-diligence',
      meta: { private: true, conversationWorkspace: 'due_diligence' },
      props: { workspaceId: 'due_diligence' },
      component: AgentConversationView,
    },
    {
      path: '/agents/anti-money-laundering',
      name: 'agent-anti-money-laundering',
      meta: { private: true, conversationWorkspace: AML_CONVERSATION_WORKSPACE },
      props: { workspaceId: AML_CONVERSATION_WORKSPACE },
      component: AgentConversationView,
    },
    {
      path: '/agents/:agentId/flow',
      name: 'agent-flow',
      meta: { private: true },
      component: AgentFlowView,
    },
    {
      path: '/agents/:agentId',
      name: 'agent-workbench',
      meta: { private: true },
      component: AgentWorkbenchView,
    },
  ],
})

export function installAuthRouting(auth: AuthController) {
  router.beforeEach(async to => {
    if (auth.phase.value === 'unknown') {
      const bootstrap = auth.bootstrap()
      if (to.meta.private) await bootstrap
    }
    if (!to.meta.private) return true
    if (['unconfirmed', 'checking'].includes(auth.phase.value)) return true
    if (!auth.user.value) return { name: 'login', replace: true }
    if (auth.phase.value === 'password-required' && to.name !== 'password') return { name: 'password', replace: true }
    if (to.meta.admin && (!to.meta.permission || !hasPermission(auth.permissions.value, to.meta.permission))) {
      return { path: firstAdminPath(auth.permissions.value) ?? '/account', replace: true }
    }
    return true
  })
}
