<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { listAgents } from '../api/agents'
import type { AgentMetadata } from '../api/agents'
import AgentDirectory from '../features/agent-directory/AgentDirectory.vue'
import { getDirectoryAgents } from '../features/agent-directory/agentEntries'

const metadata = ref<AgentMetadata[]>([])
const loading = ref(true)
const error = ref('')
const agents = computed(() => getDirectoryAgents(metadata.value))
async function load() {
  loading.value = true
  error.value = ''
  try { metadata.value = await listAgents() }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '智能体目录加载失败。' }
  finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <AgentDirectory :agents="agents" :loading="loading" :error="error" @retry="load" />
</template>
