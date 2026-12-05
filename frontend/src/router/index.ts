import { createRouter, createWebHistory } from 'vue-router'
import { adminRoute } from '../admin/routes'
import type { AdminPermission } from '../admin/features/permissions'
import { clientRoutes } from '../client/routes'
import type { ConversationWorkspaceId } from '../client/features/conversation-assistant/types'
import type { AuthController } from '../shared/identity/types'
import { decideRouteAccess } from './access'

declare module 'vue-router' {
  interface RouteMeta {
    private?: boolean
    admin?: boolean
    conversationWorkspace?: ConversationWorkspaceId | 'due_diligence'
    permission?: AdminPermission
  }
}

export const router = createRouter({
  history: createWebHistory(),
  routes: [...clientRoutes, adminRoute],
})

export function installAuthRouting(auth: AuthController) {
  return router.beforeEach(async to => {
    if (auth.phase.value === 'unknown') {
      const bootstrap = auth.bootstrap()
      if (to.meta.private) await bootstrap
    }
    return decideRouteAccess(to, auth).redirect ?? true
  })
}
