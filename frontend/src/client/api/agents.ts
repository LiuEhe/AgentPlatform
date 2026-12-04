import { apiRequest } from '../../shared/http/client'
import type { AgentGraph } from '../features/institution-review/types'

export interface AgentMetadata { agent_id: string; name: string; description: string; enabled: boolean }

export async function listAgents() {
  const signal = AbortSignal.timeout(10_000)
  try {
    return await apiRequest<AgentMetadata[]>('/api/v1/agents', { signal }, 'json', 'bootstrap')
  } catch (error) {
    if (signal.aborted) throw new Error('智能体目录请求超时，请重试。', { cause: error })
    throw error
  }
}

export const getAgentGraph = (agentId: string) => apiRequest<AgentGraph>(`/api/v1/agents/${encodeURIComponent(agentId)}/graph`)
