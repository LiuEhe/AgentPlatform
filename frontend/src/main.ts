import { computed, createApp, watch } from 'vue'
// Keep feature styles eager and ordered; navigation must not change the cascade.
import './client/features/auth/auth.css'
import './style.css'
import './client/views/public-pages.css'
import './client/features/agent-directory/agent-directory.css'
import './client/features/conversation-assistant/conversation.css'
import './client/features/conversation-assistant/due-diligence.css'
import './client/features/institution-review/review.css'
import './shared/identity/account.css'
import App from './App.vue'
import { router, installAuthRouting } from './router'
import { authKey, createAuthController } from './shared/identity/useAuth'
import { authApi } from './shared/identity/authApi'
import { installAuthHooks } from './shared/http/client'
import { firstAdminPath } from './admin/features/permissions'
import { decideRouteAccess } from './router/access'
import { adminEntryKey } from './shared/identity/accountMenuEntry'

const auth = createAuthController(authApi)
installAuthHooks({ capture: auth.capture, captureAdmin: auth.captureAdmin, isCurrent: auth.isCurrent, onAuthError(error, ticket) {
  if (error.status === 401) auth.invalidate('expired')
  else if (error.code === 'AUTH_CONTEXT_CHANGED') auth.invalidate('context-changed')
  else if (error.code === 'PASSWORD_CHANGE_REQUIRED') { auth.invalidate('password-required'); void auth.revalidate() }
  else if (error.code === 'STORAGE_UNAVAILABLE') void auth.revalidate()
  else if (error.code === 'FORBIDDEN' && ticket.accessVersion !== undefined) void auth.revalidate()
} })
installAuthRouting(auth)
watch([auth.phase, auth.permissions, router.currentRoute], ([, , route]) => {
  const { redirect } = decideRouteAccess(route, auth)
  if (redirect) void router.replace(redirect)
})
createApp(App)
  .provide(authKey, auth)
  .provide(adminEntryKey, computed(() => firstAdminPath(auth.permissions.value)))
  .use(router)
  .mount('#app')
