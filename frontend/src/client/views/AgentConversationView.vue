<script setup lang="ts">
import ConversationWorkspace from '../features/conversation-assistant/ConversationWorkspace.vue'
import { workspaceProfiles } from '../features/conversation-assistant/workspaceProfiles'
import { DEFAULT_CONVERSATION_WORKSPACE } from '../features/conversation-assistant/types'
import type { ConversationWorkspaceId } from '../features/conversation-assistant/types'
import { useAgentAvailability } from '../features/agent-directory/useAgentAvailability'

defineOptions({ name: 'AgentConversationView' })
const props = withDefaults(defineProps<{ workspaceId?: ConversationWorkspaceId }>(), { workspaceId: DEFAULT_CONVERSATION_WORKSPACE })
const { disabled, checking, refresh } = useAgentAvailability(() => props.workspaceId)
</script>

<template>
  <ConversationWorkspace :profile="workspaceProfiles[workspaceId]" :agent-disabled="disabled"
    :checking-availability="checking" @refresh-availability="refresh" />
</template>
