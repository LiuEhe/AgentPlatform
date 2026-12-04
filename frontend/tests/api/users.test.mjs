import assert from 'node:assert/strict'
import { test, vi } from 'vitest'
import * as users from '../../src/client/api/users'
import { getUserAvatar, getUserProfile } from '../../src/admin/api'
import { apiRequest } from '../../src/shared/http/client'
import { getAvatar } from '../../src/shared/identity/avatarApi'

vi.mock('../../src/shared/http/client', () => ({ apiRequest: vi.fn(async () => ({})) }))

function fixture() {
  apiRequest.mockClear()
  return { ...users, calls: apiRequest.mock.calls }
}

test('profile patch preserves omitted and explicitly cleared fields', async () => {
  const f = fixture()
  await f.getProfile()
  assert.equal(f.calls[0][0], '/api/v1/users/me')
  await f.updateProfile({ bio: 'hello', email: null })
  assert.deepEqual(JSON.parse(f.calls[1][1].body), { bio: 'hello', email: null })
  await getUserProfile('a/b')
  assert.equal(f.calls[2][0], '/api/v1/admin/users/a%2Fb')
  assert.equal(f.calls[2][3], 'admin')
})
test('avatar uses multipart, bound blob API and empty delete response', async () => {
  const f = fixture(), signal = new AbortController().signal
  await f.uploadAvatar(new File(['image'], 'a.png', { type: 'image/png' }), signal)
  assert.ok(f.calls[0][1].body instanceof FormData)
  assert.equal(f.calls[0][1].headers, undefined)
  assert.equal(f.calls[0][1].signal, signal)
  await getAvatar(signal)
  assert.deepEqual(f.calls[1], ['/api/v1/users/me/avatar', { signal }, 'blob'])
  await getUserAvatar('a/b', signal)
  assert.deepEqual(f.calls[2], ['/api/v1/admin/users/a%2Fb/avatar', { signal }, 'blob', 'admin'])
  await f.removeAvatar(signal)
  assert.equal(f.calls[3][1].method, 'DELETE')
  assert.equal(f.calls[3][2], 'empty')
})
