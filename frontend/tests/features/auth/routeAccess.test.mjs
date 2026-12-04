import assert from 'node:assert/strict'
import { ref } from 'vue'
import { test } from 'vitest'
import { decideRouteAccess } from '../../../src/router/access'

test('private deep links honor identity, implied grants and permission changes', () => {
  const auth = {
    phase: ref('unconfirmed'),
    user: ref({ user_id: 'a' }),
    permissions: ref(['users.manage']),
  }
  const users = { name: 'admin-users', meta: { private: true, admin: true, permission: 'users.read' } }
  assert.deepEqual(decideRouteAccess(users, auth), { showPrivate: false })

  auth.phase.value = 'authenticated'
  assert.deepEqual(decideRouteAccess(users, auth), { showPrivate: true })

  auth.permissions.value = ['monitoring.read']
  assert.deepEqual(decideRouteAccess(users, auth), {
    showPrivate: false, redirect: { path: '/admin/overview', replace: true },
  })
  auth.permissions.value = []
  assert.deepEqual(decideRouteAccess(users, auth), {
    showPrivate: false, redirect: { path: '/account', replace: true },
  })

  auth.phase.value = 'password-required'
  assert.deepEqual(decideRouteAccess(users, auth), {
    showPrivate: false, redirect: { name: 'password', replace: true },
  })
  assert.deepEqual(decideRouteAccess({ name: 'password', meta: { private: true } }, auth), { showPrivate: true })
})
