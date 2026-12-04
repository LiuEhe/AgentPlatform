import { apiRequest } from '../http/client'

export const getAvatar = (signal?: AbortSignal) =>
  apiRequest<Blob>('/api/v1/users/me/avatar', { signal }, 'blob')
