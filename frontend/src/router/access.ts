import type { RouteLocationNormalized, RouteLocationRaw } from 'vue-router'
import { firstAdminPath, hasPermission } from '../admin/features/permissions'
import type { AuthController } from '../shared/identity/types'

export function decideRouteAccess(
  to: Pick<RouteLocationNormalized, 'name' | 'meta'>,
  auth: AuthController,
): { showPrivate: boolean; redirect?: RouteLocationRaw } {
  const phase = auth.phase.value
  if (!to.meta.private || phase === 'unknown' || phase === 'checking' || phase === 'unconfirmed') {
    return { showPrivate: false }
  }
  if (!auth.user.value || phase === 'anonymous' || phase === 'logout-pending') {
    return { showPrivate: false, redirect: { name: 'login', replace: true } }
  }
  if (phase === 'password-required' && to.name !== 'password') {
    return { showPrivate: false, redirect: { name: 'password', replace: true } }
  }
  if (to.meta.admin) {
    const grants = auth.permissions.value
    const permission = to.meta.permission
    if (!permission || !hasPermission(grants, permission)) {
      return { showPrivate: false, redirect: { path: firstAdminPath(grants) ?? '/account', replace: true } }
    }
  }
  return { showPrivate: true }
}
