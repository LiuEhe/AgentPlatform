<script setup lang="ts">
import { onActivated, onDeactivated, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowLeft, ArrowUpRight, CircleAlert, Menu } from '@lucide/vue'
import ConversationComposer from './ConversationComposer.vue'
import ConversationMessages from './ConversationMessages.vue'
import ConversationAttachments from './ConversationAttachments.vue'
import AttachmentPreview from './AttachmentPreview.vue'
import ConversationHistory from './ConversationHistory.vue'
import AccountMenu from '../auth/AccountMenu.vue'
import { useAuth } from '../auth/useAuth'
import { useConversation } from './useConversation'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import ThemeSwitcher from '../../components/ThemeSwitcher.vue'
import ModelSelector from '../../components/workbench/ModelSelector.vue'
import type { FileView } from './types'

import type { ConversationWorkspaceProfile } from './workspaceProfiles'

const props = defineProps<{ profile: ConversationWorkspaceProfile }>()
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
onActivated(() => { void initialize() })
onDeactivated(() => { historyDialog.value?.close(); previewFile.value = null; closeDeletion(); suspend() })
watch(sessionId, () => { previewFile.value = null })
function attach(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) void upload(file)
  input.value = ''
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
  <section class="conversation-page">
    <aside class="conversation-sidebar">
      <ConversationHistory :sessions="sessions" :active-id="sessionId" :disabled="initializing || deleting" :delete-disabled="!canDelete" :has-more="hasMoreSessions" :loading="initializing || loadingHistory" :history-label="profile.historyLabel" :empty-history="profile.emptyHistory" :new-label="profile.newLabel" @more="loadMoreSessions" @select="select" @delete="requestDeletion" @new="create" />
    </aside>
    <div class="conversation-main">
      <header class="conversation-header">
        <div class="row">
          <button class="icon-button mobile-history" type="button" :aria-label="`打开${profile.historyLabel}`" @click="historyDialog?.showModal()"><Menu :size="20" aria-hidden="true" /></button>
          <RouterLink class="back-link" to="/agents"><ArrowLeft :size="16" aria-hidden="true" />智能体</RouterLink><span class="breadcrumb-separator">/</span><span>{{ profile.name }}</span>
        </div>
          <div class="header-actions">
            <ThemeSwitcher />
            <AccountMenu />
          </div>
      </header>
      <div class="chat-column" :class="{ 'is-empty': !messages.length }">
        <div v-if="!messages.length" class="chat-welcome">
          <div class="eyebrow"><component :is="profile.icon" :size="21" aria-hidden="true" />{{ profile.name }}</div>
          <h1>{{ profile.heading }}</h1>
          <p>{{ sessionId ? profile.welcome : profile.noSessionWelcome ?? profile.welcome }}</p>
          <p v-if="profile.scopeHint" class="conversation-scope-hint">{{ profile.scopeHint }}</p>
        </div>
        <template v-else>
          <div class="dialogue-heading"><h1>{{ profile.name }}</h1><span class="muted small">已加载 {{ messages.length }} 条消息</span></div>
          <ConversationMessages :assistant-name="profile.name" :assistant-icon="profile.icon" :session-id="sessionId" :earlier="hasEarlierMessages" :loading-earlier="loadingEarlier" @load-earlier="loadEarlierMessages" :messages="messages" :files="files" :busy="busy && !initializing && !uploading" :stage="activeRun?.stage ?? ''" :streaming-text="streamingText" @preview="previewFile = $event" />
        </template>
        <div class="input-dock">
          <div v-if="deletionError" class="conversation-error" role="alert"><CircleAlert :size="18" aria-hidden="true" /><span>{{ deletionError }}</span></div>
          <div v-for="item in pendingDeletions" :key="item.session_id" class="conversation-error" role="status">
            <span>{{ item.phase === 'cleanup_pending' ? '有一段对话的附件尚待清理。' : '有一段对话的删除结果尚未确认。' }}</span>
            <button class="text-button" type="button" :disabled="!canDelete" @click="retryDeletion(item.session_id)">{{ item.phase === 'cleanup_pending' ? '重试清理' : '重试删除' }}</button>
          </div>
          <div v-if="error" class="conversation-error" role="alert">
            <CircleAlert :size="18" aria-hidden="true" /><span>{{ error }}</span><button v-if="retryable" class="text-button" type="button" @click="retry">重试</button>
          </div>
          <ConversationComposer v-model="draft" :placeholder="sessionId ? profile.composerPlaceholder : profile.disabledPlaceholder" :disabled="busy || !sessionId" :has-attachments="selectedFileIds.length > 0"
            :can-stop="Boolean(!deleting && !initializing && activeRun && !['succeeded', 'failed', 'cancelled'].includes(activeRun.status))"
            @send="send" @attach="fileInput?.click()" @stop="stop">
            <ConversationAttachments v-model:selected-ids="selectedFileIds" :files="files" :uploading="uploading" :disabled="busy" @preview="previewFile = $event" />
            <template #model><ModelSelector v-model="selectedModelId" :disabled="busy || modelSelectionLocked" /></template>
          </ConversationComposer>
          <input ref="fileInput" class="visually-hidden" type="file" :accept="profile.accept" aria-label="选择附件" @change="attach" />
          <p v-if="initializing" class="input-note" role="status">正在连接会话…</p>
          <p v-else class="input-note">{{ profile.inputNote }}</p>
        </div>
        <div v-if="!messages.length && (sessionId || profile.noSessionWelcome)" class="prompts">
          <button v-for="prompt in profile.prompts" :key="prompt.label" class="prompt" type="button" :disabled="busy || !sessionId" @click="draft = prompt.text">{{ prompt.label }}<ArrowUpRight :size="14" aria-hidden="true" /></button>
        </div>
      </div>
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
