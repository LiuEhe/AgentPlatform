<script setup lang="ts">
import { computed, onActivated, onDeactivated, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowLeft, ArrowUpRight, Menu } from '@lucide/vue'
import ConversationComposer from './ConversationComposer.vue'
import ConversationMessages from './ConversationMessages.vue'
import ConversationAttachments from './ConversationAttachments.vue'
import AttachmentPreview from './AttachmentPreview.vue'
import ConversationHistory from './ConversationHistory.vue'
import AmlConversationTools from './AmlConversationTools.vue'
import AmlReviewWorkspace from './AmlReviewWorkspace.vue'
import ConversationNotices from './ConversationNotices.vue'
import AccountMenu from '../../../shared/identity/AccountMenu.vue'
import { useAuth } from '../../../shared/identity/useAuth'
import { useConversation } from './useConversation'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import ThemeSwitcher from '../../../shared/components/ThemeSwitcher.vue'
import ModelSelector from '../../components/workbench/ModelSelector.vue'
import type { FileView } from './types'
import { AML_CONVERSATION_WORKSPACE, CONVERSATION_FILE_LIMIT, isTerminal } from './types'

import type { ConversationWorkspaceProfile } from './workspaceProfiles'

const props = defineProps<{ profile: ConversationWorkspaceProfile; agentDisabled?: boolean; checkingAvailability?: boolean }>()
defineEmits<{ refreshAvailability: [] }>()
const { sessionId, sessions, messages, files, selectedFileIds, draft, activeRun, streamingText, busy,
  initializing, uploading, error, retryable, initialize, send, upload, stop, newSession,
  selectedModelId, modelSelectionLocked,
  deleting, canDelete, pendingDeletions, deletionError, deleteSession, retryDeletion, hasDraft,
  switchSession, suspend, retry, loadMoreSessions, loadEarlierMessages, hasMoreSessions, hasEarlierMessages, loadingHistory, loadingEarlier } = useConversation({ auth: useAuth(), workspaceId: props.profile.workspaceId })
const fileInput = ref<HTMLInputElement>()
const previewFile = ref<FileView | null>(null)
const historyDialog = ref<HTMLDialogElement>()
const deletionTarget = ref<{ id: string; title: string; hasDraft: boolean } | null>(null)
const deletionTrigger = ref<HTMLElement | null>(null)
const aml = props.profile.workspaceId === AML_CONVERSATION_WORKSPACE
const chatProfile = props.profile.workspaceId !== AML_CONVERSATION_WORKSPACE ? props.profile : undefined
const uploadError = ref('')
const canStop = computed(() => !deleting.value && !initializing.value && !!activeRun.value && !isTerminal(activeRun.value.status))
onActivated(() => { void initialize() })
onDeactivated(() => { historyDialog.value?.close(); previewFile.value = null; closeDeletion(); suspend() })
watch(sessionId, () => {
  previewFile.value = null
  uploadError.value = ''
})
function attach(event: Event) {
  const input = event.target as HTMLInputElement
  const selected = Array.from(input.files ?? [])
  input.value = ''
  if (!selected.length) return
  if (!aml) { void upload(selected[0]!); return }
  const supportsFile = (name: string) => /\.(xlsx|pdf|docx)$/i.test(name)
  const supported = selected.filter(file => supportsFile(file.name) && file.size > 0)
  if (selectedFileIds.value.length + supported.length > CONVERSATION_FILE_LIMIT) {
    uploadError.value = `每轮最多选择 ${CONVERSATION_FILE_LIMIT} 份材料。`
    return
  }
  uploadError.value = supported.length < selected.length
    ? '请选择非空的 XLSX、PDF 或 DOCX 材料。' : ''
  if (supported.length) void upload(supported)
}
function addMaterial(id: string) {
  if (busy.value || modelSelectionLocked.value || selectedFileIds.value.length >= CONVERSATION_FILE_LIMIT || selectedFileIds.value.includes(id)) return
  selectedFileIds.value = [...selectedFileIds.value, id]
  uploadError.value = ''
}
function submitAml(content: string) {
  if (props.agentDisabled || busy.value || !sessionId.value || modelSelectionLocked.value) return
  draft.value = content
  void send()
}
function select(id: string) { historyDialog.value?.close(); void switchSession(id) }
function create() { historyDialog.value?.close(); void newSession() }
function requestDeletion(id: string) {
  if (!canDelete.value) return
  const target = sessions.value.find(item => item.session_id === id)
  if (!target) return
  deletionTrigger.value = historyDialog.value?.open
    ? document.querySelector<HTMLElement>('.mobile-history') : document.activeElement as HTMLElement | null
  historyDialog.value?.close()
  deletionTarget.value = { id, title: target.title, hasDraft: hasDraft(id) }
}
function closeDeletion() {
  deletionTarget.value = null
}
async function confirmDeletion() {
  const id = deletionTarget.value?.id
  if (!id || !canDelete.value) return
  closeDeletion()
  await deleteSession(id)
}
</script>

<template>
  <section class="conversation-page" :class="{ 'aml-workspace': aml }">
    <aside class="conversation-sidebar">
      <ConversationHistory :sessions="sessions" :active-id="sessionId" :disabled="initializing || deleting" :delete-disabled="!canDelete" :has-more="hasMoreSessions" :loading="initializing || loadingHistory" :history-label="profile.historyLabel" :empty-history="profile.emptyHistory" :new-label="profile.newLabel" @more="loadMoreSessions" @select="select" @delete="requestDeletion" @new="create" />
    </aside>
    <div class="conversation-main">
      <header class="conversation-header">
        <div class="row">
          <button class="icon-button mobile-history" type="button" :aria-label="`打开${profile.historyLabel}`" @click="historyDialog?.showModal()"><Menu :size="20" aria-hidden="true" /></button>
          <RouterLink class="back-link" to="/agents" aria-label="返回智能体目录"><ArrowLeft :size="16" aria-hidden="true" /><span>智能体</span></RouterLink><span class="breadcrumb-separator">/</span><span>{{ profile.name }}</span>
        </div>
          <div class="header-actions">
            <ThemeSwitcher />
            <AccountMenu />
          </div>
      </header>
      <p v-if="agentDisabled" class="inline-note" role="status">
        此智能体已停用。你仍可查看历史和已有报告。
        <button type="button" class="text-button" :disabled="checkingAvailability" @click="$emit('refreshAvailability')">刷新状态</button>
      </p>
      <AmlReviewWorkspace v-if="aml" :key="sessionId ?? 'new'" :messages="messages" :files="files"
        :selected-ids="selectedFileIds" :loading="initializing" :processing="canStop" :uploading="uploading"
        :controls-disabled="busy || modelSelectionLocked" @preview="previewFile = $event"
        @remove="id => { selectedFileIds = selectedFileIds.filter(value => value !== id) }">
        <template #notices>
          <ConversationNotices :deletion-error="deletionError" :pending-deletions="pendingDeletions" :can-delete="canDelete"
            :error="error" :retryable="retryable" @retry="retry" @retry-deletion="retryDeletion" />
        </template>
        <template #controls>
          <AmlConversationTools v-model:draft="draft" v-model:selected-ids="selectedFileIds" :messages="messages" :files="files"
            :disabled="agentDisabled || !sessionId || busy || modelSelectionLocked" :can-stop="canStop" :upload-error="uploadError"
            @add-material="addMaterial" @submit="submitAml" @attach="fileInput?.click()" @stop="stop" @preview="previewFile = $event">
            <template #model><ModelSelector v-model="selectedModelId" :disabled="busy || modelSelectionLocked" /></template>
          </AmlConversationTools>
        </template>
      </AmlReviewWorkspace>
      <div v-else-if="chatProfile" class="chat-column" :class="{ 'is-empty': !messages.length }">
        <div v-if="!messages.length" class="chat-welcome">
          <div class="eyebrow"><component :is="chatProfile.icon" :size="21" aria-hidden="true" />{{ profile.name }}</div>
          <h1>{{ chatProfile.heading }}</h1>
          <p>{{ sessionId ? chatProfile.welcome : chatProfile.noSessionWelcome ?? chatProfile.welcome }}</p>
        </div>
        <template v-else>
          <div class="dialogue-heading"><h1>{{ profile.name }}</h1><span class="muted small">已加载 {{ messages.length }} 条消息</span></div>
          <ConversationMessages :assistant-name="profile.name" :assistant-icon="chatProfile.icon" :session-id="sessionId" :earlier="hasEarlierMessages" :loading-earlier="loadingEarlier" @load-earlier="loadEarlierMessages" :messages="messages" :files="files" :busy="busy && !initializing && !uploading" :stage="activeRun?.stage ?? ''" :streaming-text="streamingText" @preview="previewFile = $event" />
        </template>
        <div class="input-dock">
          <ConversationNotices :deletion-error="deletionError" :pending-deletions="pendingDeletions" :can-delete="canDelete"
            :error="error" :retryable="retryable" @retry="retry" @retry-deletion="retryDeletion" />
          <ConversationComposer v-model="draft" :placeholder="sessionId ? chatProfile.composerPlaceholder : chatProfile.disabledPlaceholder" :disabled="agentDisabled || busy || !sessionId" :has-attachments="selectedFileIds.length > 0"
            :can-stop="canStop"
            @send="send" @attach="fileInput?.click()" @stop="stop">
            <ConversationAttachments v-model:selected-ids="selectedFileIds" :files="files" :uploading="uploading" :disabled="busy" @preview="previewFile = $event" />
            <template #model><ModelSelector v-model="selectedModelId" :disabled="busy || modelSelectionLocked" /></template>
          </ConversationComposer>
          <p v-if="initializing" class="input-note" role="status">正在连接会话…</p>
          <p v-else class="input-note">{{ chatProfile.inputNote }}</p>
        </div>
        <div v-if="chatProfile.prompts.length && !messages.length && (sessionId || chatProfile.noSessionWelcome)" class="prompts">
          <button v-for="prompt in chatProfile.prompts" :key="prompt.label" class="prompt" type="button" :disabled="busy || !sessionId" @click="draft = prompt.text">{{ prompt.label }}<ArrowUpRight :size="14" aria-hidden="true" /></button>
        </div>
      </div>
      <input ref="fileInput" hidden type="file" :accept="profile.accept" :multiple="aml" @change="attach" />
    </div>
    <dialog ref="historyDialog" class="history-dialog" :aria-label="profile.historyLabel" @click="($event.target === historyDialog) && historyDialog?.close()">
      <ConversationHistory :sessions="sessions" :active-id="sessionId" :disabled="initializing || deleting" :delete-disabled="!canDelete" :has-more="hasMoreSessions" :loading="initializing || loadingHistory" :history-label="profile.historyLabel" :empty-history="profile.emptyHistory" :new-label="profile.newLabel" @more="loadMoreSessions" closable @select="select" @delete="requestDeletion" @new="create" @close="historyDialog?.close()" />
    </dialog>
    <AttachmentPreview v-if="previewFile && sessionId" :file="previewFile" :session-id="sessionId" @close="previewFile = null" />
    <ConfirmDialog id="delete-session" :open="deletionTarget !== null" title="永久删除对话？" confirm-label="永久删除" variant="danger"
      :subject="deletionTarget?.title" subject-label="会话" :return-focus="deletionTrigger" :confirm-disabled="!canDelete" @update:open="open => { if (!open) closeDeletion() }" @confirm="confirmDeletion">
      <p>将永久删除此对话、消息和上传文件，无法恢复。</p>
      <p v-if="deletionTarget?.hasDraft">此对话尚未发送的草稿也将被清除。</p>
    </ConfirmDialog>
  </section>
</template>
