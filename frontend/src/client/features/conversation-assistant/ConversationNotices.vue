<script setup lang="ts">
import { CircleAlert } from '@lucide/vue'
import type { PendingSessionDeletion } from './types'

defineProps<{
  deletionError: string; pendingDeletions: PendingSessionDeletion[]; canDelete: boolean
  error: string; retryable: boolean
}>()
const emit = defineEmits<{ retry: []; 'retry-deletion': [id: string] }>()
</script>

<template>
  <div v-if="deletionError" class="conversation-error" role="alert"><CircleAlert :size="18" aria-hidden="true" /><span>{{ deletionError }}</span></div>
  <div v-for="item in pendingDeletions" :key="item.session_id" class="conversation-error" role="status">
    <span>{{ item.phase === 'cleanup_pending' ? '有一段对话的附件尚待清理。' : '有一段对话的删除结果尚未确认。' }}</span>
    <button class="text-button" type="button" :disabled="!canDelete" @click="emit('retry-deletion', item.session_id)">{{ item.phase === 'cleanup_pending' ? '重试清理' : '重试删除' }}</button>
  </div>
  <div v-if="error" class="conversation-error" role="alert">
    <CircleAlert :size="18" aria-hidden="true" /><span>{{ error }}</span>
    <button v-if="retryable" class="text-button" type="button" @click="emit('retry')">重试</button>
  </div>
</template>
