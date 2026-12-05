import type { RouteRecordRaw } from 'vue-router'
import AgentHomeView from './views/AgentHomeView.vue'
import AgentPlazaView from './views/AgentPlazaView.vue'
import AgentWorkbenchView from './views/AgentWorkbenchView.vue'
import AgentFlowView from './views/AgentFlowView.vue'
import AgentConversationView from './views/AgentConversationView.vue'
import DueDiligenceWorkbench from './features/due-diligence/DueDiligenceWorkbench.vue'
import LoginView from './views/LoginView.vue'
import RegisterView from './views/RegisterView.vue'
import AccountView from './views/AccountView.vue'
import PasswordView from './views/PasswordView.vue'
import { AML_CONVERSATION_WORKSPACE, DEFAULT_CONVERSATION_WORKSPACE } from './features/conversation-assistant/types'

export const clientRoutes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: LoginView },
  { path: '/register', name: 'register', component: RegisterView },
  { path: '/account', name: 'account', component: AccountView, meta: { private: true } },
  { path: '/account/password', name: 'password', component: PasswordView, meta: { private: true } },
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
    component: DueDiligenceWorkbench,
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
]
