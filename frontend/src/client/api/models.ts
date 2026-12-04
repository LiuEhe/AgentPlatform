import { apiRequest } from '../../shared/http/client'

export interface ModelOption {
  id: string
  label: string
  review: boolean
}

export interface ModelDirectory {
  default_model_id: string | null
  models: ModelOption[]
}

export const getModelDirectory = (signal?: AbortSignal) =>
  apiRequest<ModelDirectory>('/api/v1/models', { signal })
