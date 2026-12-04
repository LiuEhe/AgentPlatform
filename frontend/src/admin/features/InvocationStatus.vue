<script setup lang="ts">
import { invocationStatuses, type InvocationStatus } from './types'

defineProps<{ status: InvocationStatus }>()
const tones: Partial<Record<InvocationStatus, string>> = { running: 'running', succeeded: 'success', failed: 'danger', interrupted: 'danger' }
</script>

<template><span class="admin-badge" :data-tone="tones[status]">{{ invocationStatuses[status] }}</span></template>
