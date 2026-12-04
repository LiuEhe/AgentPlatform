import { onBeforeUnmount, ref, watch } from 'vue'
import { listAgents } from '../../api/agents'

export function useAgentAvailability(agentId: () => string | null) {
  const disabled = ref(false)
  const checking = ref(false)
  let sequence = 0

  async function refresh() {
    const target = agentId()
    const current = ++sequence
    if (!target) {
      disabled.value = false
      checking.value = false
      return
    }
    checking.value = true
    try {
      const agents = await listAgents()
      if (current === sequence) disabled.value = agents.find(agent => agent.agent_id === target)?.enabled === false
    } catch {
      // A failed directory read does not change the last known availability.
    } finally {
      if (current === sequence) checking.value = false
    }
  }

  watch(agentId, () => { disabled.value = false; void refresh() }, { immediate: true })
  onBeforeUnmount(() => { sequence++ })
  return { disabled, checking, refresh }
}
