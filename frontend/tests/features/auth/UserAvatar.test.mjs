// @vitest-environment jsdom
import assert from 'node:assert/strict'
import { test, vi } from 'vitest'
import { mount, find, flush, auth, vue, mocked } from '../../helpers/componentTestHarness.mjs'
import { createAuthController } from '../../../src/shared/identity/useAuth'
import UserAvatar from '../../../src/shared/identity/UserAvatar.vue'

vi.mock('../../../src/shared/identity/useAuth', async original => ({ ...await original(), useAuth: mocked('./useAuth', 'useAuth') }))

test('late avatar does not replace new target and urls are revoked', async () => {
  const previousCreate = URL.createObjectURL, previousRevoke = URL.revokeObjectURL
  const requests = [], revoked = [], identity = auth()
  URL.createObjectURL = blob => 'blob:' + blob.id
  URL.revokeObjectURL = url => revoked.push(url)
  const loader = id => signal => new Promise(resolve => requests.push({ id, signal, resolve }))
  const props = vue.reactive({
    hasAvatar: true, loadAvatar: loader('a'), captureTicket: identity.captureAdmin, revision: 1, alt: 'Alice',
  })
  const f = mount(UserAvatar, { './useAuth': { useAuth: () => identity } }, props)
  try {
    await flush()
    props.loadAvatar = loader('b')
    await flush()
    assert.equal(requests[0].signal.aborted, true)
    assert.equal(requests[1].id, 'b')
    requests[1].resolve({ id: 'b' })
    await flush()
    requests[0].resolve({ id: 'a' })
    await flush()
    assert.equal(find(f.root, n => n.tag === 'img').src, 'blob:b')
    props.revision++
    await flush()
    requests[2].resolve({ id: 'b-new' })
    await flush()
    assert.equal(find(f.root, n => n.tag === 'img').src, 'blob:b-new')
    assert.ok(revoked.includes('blob:b'))
  } finally {
    f.app.unmount()
    assert.equal(requests[2].signal.aborted, true)
    assert.ok(revoked.includes('blob:b-new'))
    URL.createObjectURL = previousCreate; URL.revokeObjectURL = previousRevoke
  }
})
test('avatar reloads after real auth checking becomes authenticated with same epoch', async () => {
  let release, reads = 0, calls = 0
  const view = () => ({ user: { user_id: 'a', has_avatar: true }, permissions: [], auth_session_id: 'one', csrf_token: 'csrf', expires_at: new Date(Date.now() + 60000).toISOString() })
  const identity = createAuthController({ me: async () => ++reads === 1 ? view() : new Promise(resolve => { release = resolve }) })
  await identity.bootstrap()
  const create = URL.createObjectURL, revoke = URL.revokeObjectURL
  URL.createObjectURL = () => 'blob:avatar'; URL.revokeObjectURL = () => {}
  const props = vue.reactive({
    hasAvatar: true, revision: 1, alt: 'Alice', captureTicket: identity.capture,
    loadAvatar: async () => { calls++; return new Blob(['image']) },
  })
  const f = mount(UserAvatar, { './useAuth': { useAuth: () => identity } }, props)
  try {
    await flush()
    assert.equal(calls, 1)
    const epoch = identity.epoch.value
    props.revision++
    const pending = identity.revalidate()
    await flush()
    assert.equal(identity.phase.value, 'checking')
    release(view()); await pending; await flush()
    assert.equal(identity.epoch.value, epoch)
    assert.equal(calls, 2)
    assert.equal(find(f.root, n => n.tag === 'img').src, 'blob:avatar')
  } finally { f.app.unmount(); identity.dispose(); URL.createObjectURL = create; URL.revokeObjectURL = revoke }
})

test('revoking admin access drops a pending avatar without changing the login epoch', async () => {
  const view = permissions => ({
    user: { user_id: 'a' }, permissions, auth_session_id: 'one', csrf_token: 'csrf',
    expires_at: new Date(Date.now() + 60000).toISOString(),
  })
  let requests = 0, releaseAccess, releaseAvatar, avatarSignal
  const identity = createAuthController({
    me: async () => ++requests === 1 ? view(['users.read']) : new Promise(resolve => { releaseAccess = resolve }),
  })
  await identity.bootstrap()
  const epoch = identity.epoch.value
  const f = mount(UserAvatar, { './useAuth': { useAuth: () => identity } }, {
    hasAvatar: true, revision: 1, alt: 'Target', captureTicket: identity.captureAdmin,
    loadAvatar: signal => new Promise(resolve => { avatarSignal = signal; releaseAvatar = resolve }),
  })
  try {
    const checking = identity.revalidate()
    await flush()
    assert.equal(avatarSignal.aborted, true)
    releaseAccess(view([]))
    await checking
    releaseAvatar(new Blob(['image']))
    await flush()
    assert.equal(identity.epoch.value, epoch)
    assert.equal(find(f.root, node => node.tag === 'img'), undefined)
  } finally { f.app.unmount(); identity.dispose() }
})
