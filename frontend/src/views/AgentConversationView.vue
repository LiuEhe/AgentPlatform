<script setup lang="ts">
import ConversationWorkspace from '../features/conversation-assistant/ConversationWorkspace.vue'
import { workspaceProfiles } from '../features/conversation-assistant/workspaceProfiles'
import { DEFAULT_CONVERSATION_WORKSPACE } from '../features/conversation-assistant/types'
import type { ConversationWorkspaceId } from '../features/conversation-assistant/types'

defineOptions({ name: 'AgentConversationView' })
withDefaults(defineProps<{ workspaceId?: ConversationWorkspaceId }>(), { workspaceId: DEFAULT_CONVERSATION_WORKSPACE })
</script>

<template>
  <ConversationWorkspace :profile="workspaceProfiles[workspaceId]" />
</template>
