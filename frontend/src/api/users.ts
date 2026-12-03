import { apiRequest } from './client'
import type { ProfilePatch, UserProfile } from '../features/auth/types'
const json = (method: string, value: unknown) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) })
export const getProfile = (signal?: AbortSignal) => apiRequest<UserProfile>('/api/v1/users/me', { signal })
export const updateProfile = (input: ProfilePatch, signal?: AbortSignal) => apiRequest<UserProfile>('/api/v1/users/me', { ...json('PATCH', input), signal })
export const uploadAvatar = (file: File, signal?: AbortSignal) => {
  const body = new FormData()
  body.append('file', file)
  return apiRequest<UserProfile>('/api/v1/users/me/avatar', { method: 'POST', body, signal })
}
export const removeAvatar = (signal?: AbortSignal) => apiRequest<void>('/api/v1/users/me/avatar', { method: 'DELETE', signal }, 'empty')
export const getAvatar = (signal?: AbortSignal) =>
  apiRequest<Blob>('/api/v1/users/me/avatar', { signal }, 'blob')
