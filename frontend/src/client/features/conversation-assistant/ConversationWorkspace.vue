<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowLeft, ArrowUpRight, Menu } from '@lucide/vue'
import ConversationComposer from './ConversationComposer.vue'
import ConversationMessages from './ConversationMessages.vue'
import ConversationAttachments from './ConversationAttachments.vue'
import AttachmentPreview from './AttachmentPreview.vue'
import ConversationHistory from './ConversationHistory.vue'
import DueDiligenceForm from './DueDiligenceForm.vue'
import DueDiligenceReport from './DueDiligenceReport.vue'
import AmlConversationTools from './AmlConversationTools.vue'
import AmlReviewWorkspace from './AmlReviewWorkspace.vue'
import ConversationNotices from './ConversationNotices.vue'
import {
  blankDiligenceScope, diligenceFollowup, exampleDiligenceScope, formatDiligenceRequest,
  isDiligenceFile, isDiligenceReport, readDiligenceRequest, type DueDiligenceScope,
} from './dueDiligenceScope'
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
const { sessionId, sessions, messages, files, selectedFileIds, draft, workspaceDraft, activeRun, streamingText, busy,
  initializing, uploading, error, retryable, initialize, send, upload, stop, newSession,
  selectedModelId, modelSelectionLocked,
  deleting, canDelete, pendingDeletions, deletionError, deleteSession, retryDeletion, hasDraft,
  switchSession, suspend, retry, loadMoreSessions, loadEarlierMessages, hasMoreSessions, hasEarlierMessages, loadingHistory, loadingEarlier } = useConversation<DueDiligenceScope>({ auth: useAuth(), workspaceId: props.profile.workspaceId })
const fileInput = ref<HTMLInputElement>()
const previewFile = ref<FileView | null>(null)
const historyDialog = ref<HTMLDialogElement>()
const deletionTarget = ref<{ id: string; title: string; hasDraft: boolean } | null>(null)
const deletionTrigger = ref<HTMLElement | null>(null)
const diligence = props.profile.workspaceId === 'due_diligence'
const aml = props.profile.workspaceId === AML_CONVERSATION_WORKSPACE
const chatProfile = props.profile.workspaceId !== AML_CONVERSATION_WORKSPACE ? props.profile : undefined
const multipleFiles = diligence || aml
const pane = ref<'scope' | 'supplement' | 'conversation' | 'report' | null>(null)
const supplementReason = ref('')
const supplementForm = ref<HTMLElement>()
let openedFollowup: string | undefined
let submittedScope: string | undefined
const reportId = ref<string>()
const uploadError = ref('')
const lastMessage = computed(() => messages.value.at(-1))
const followup = computed(() => {
  const message = lastMessage.value
  if (!diligence || message?.role !== 'assistant' || !message.run_id) return undefined
  if (activeRun.value?.run_id === message.run_id && activeRun.value.status !== 'succeeded') return undefined
  const reason = diligenceFollowup(message.content.trim())
  return reason ? { message, reason } : undefined
})
const latestReport = computed(() => diligence && messages.value.filter(item => item.role === 'assistant' && isDiligenceReport(item.content)).at(-1))
const report = computed(() => {
  if (!diligence || initializing.value || pane.value === 'scope' || pane.value === 'supplement' || pane.value === 'conversation') return undefined
  const message = pane.value === 'report' ? messages.value.find(item => item.message_id === reportId.value) : lastMessage.value
  return message?.role === 'assistant' && isDiligenceReport(message.content) ? message : undefined
})
const canStop = computed(() => !deleting.value && !initializing.value && !!activeRun.value && !isTerminal(activeRun.value.status))
const resumableScope = computed(() => {
  const message = lastMessage.value
  if (!workspaceDraft.value || !selectedFileIds.value.length || message?.role !== 'user') return false
  return matchesScopeSubmission(message.content, selectedFileIds.value)
})
const showScope = computed(() => diligence && (pane.value === 'scope' || pane.value === 'supplement' ||
  (pane.value === null && !canStop.value && (!messages.value.length || resumableScope.value))))
const availableMaterials = computed(() => diligence ? files.value.filter(file =>
  isDiligenceFile(file.original_name) && !selectedFileIds.value.includes(file.file_id)) : [])
let restoredRun: string | undefined
onActivated(() => { void initialize() })
onDeactivated(() => { historyDialog.value?.close(); previewFile.value = null; closeDeletion(); suspend() })
watch(sessionId, () => {
  previewFile.value = null
  pane.value = null
  reportId.value = undefined
  uploadError.value = ''
  supplementReason.value = ''
  openedFollowup = undefined
  submittedScope = undefined
})
watch(lastMessage, (message, previous) => {
  if (!diligence || message?.message_id === previous?.message_id || message?.role !== 'user') return
  if ((pane.value === 'scope' || pane.value === 'supplement') && matchesScopeSubmission(message.content, message.file_ids)) pane.value = null
})
watch([activeRun, messages], ([run, history]) => {
  if (!diligence || run?.status !== 'cancelled' || run.run_id === restoredRun || !workspaceDraft.value) return
  const submitted = history.find(message => message.run_id === run.run_id && message.role === 'user')
  if (!submitted || !matchesScopeSubmission(submitted.content, submitted.file_ids)) return
  restoredRun = run.run_id
  selectedFileIds.value = [...submitted.file_ids]
  pane.value = readDiligenceRequest(submitted.content, filesFor(submitted.file_ids))?.supplement ? 'supplement' : 'scope'
})
function filesFor(ids: string[]) {
  return files.value.filter(file => ids.includes(file.file_id))
}
function matchesScopeSubmission(content: string, ids: string[]) {
  if (content === submittedScope) return true
  const selected = filesFor(ids)
  const request = readDiligenceRequest(content, selected)
  return !!workspaceDraft.value && !!request &&
    content === formatDiligenceRequest(workspaceDraft.value, selected, request.supplement)
}
async function openSupplement() {
  const current = followup.value
  if (!current || busy.value || modelSelectionLocked.value) return
  if (openedFollowup !== current.message.message_id) {
    const turns = messages.value.filter(message => message.role === 'user')
    const start = turns.filter(message => /^\s*发起尽调(?=$|[\s：:，,。；;])/.test(message.content)).at(-1)
    const investigation = start ? turns.slice(turns.indexOf(start)) : turns
    const lastSelection = investigation.filter(message => message.file_ids.length).at(-1)
    if (!selectedFileIds.value.length && lastSelection)
      selectedFileIds.value = filesFor(lastSelection.file_ids).filter(file => isDiligenceFile(file.original_name)).map(file => file.file_id)
    if (!workspaceDraft.value) {
      const selected = filesFor(selectedFileIds.value)
      for (const turn of investigation) {
        const request = readDiligenceRequest(turn.content, selected, workspaceDraft.value)
        if (request) workspaceDraft.value = request.scope
      }
    }
    openedFollowup = current.message.message_id
  }
  supplementReason.value = current.reason
  pane.value = 'supplement'
  await nextTick()
  supplementForm.value?.querySelector('h1')?.focus()
}
function openScope() {
  if (followup.value && !busy.value && !modelSelectionLocked.value) void openSupplement()
  else if (!showScope.value) pane.value = 'scope'
}
function attach(event: Event) {
  const input = event.target as HTMLInputElement
  const selected = Array.from(input.files ?? [])
  input.value = ''
  if (!selected.length) return
  if (!multipleFiles) { void upload(selected[0]!); return }
  const supportsFile = aml ? (name: string) => /\.(xlsx|pdf|docx)$/i.test(name) : isDiligenceFile
  const supported = selected.filter(file => supportsFile(file.name) && file.size > 0)
  if (selectedFileIds.value.length + supported.length > CONVERSATION_FILE_LIMIT) {
    uploadError.value = `每轮最多选择 ${CONVERSATION_FILE_LIMIT} 份材料。`
    return
  }
  uploadError.value = supported.length < selected.length
    ? (aml ? '请选择非空的 XLSX、PDF 或 DOCX 材料。' : '请选择非空的 PDF 或 XLSX 材料。') : ''
  if (supported.length) void upload(supported)
}
function addMaterial(id: string) {
  if (busy.value || modelSelectionLocked.value || selectedFileIds.value.length >= CONVERSATION_FILE_LIMIT || selectedFileIds.value.includes(id)) return
  selectedFileIds.value = [...selectedFileIds.value, id]
  uploadError.value = ''
}
function submitScope(content: string) {
  if (props.agentDisabled || busy.value || !sessionId.value || modelSelectionLocked.value) return
  if (pane.value !== 'supplement') pane.value = 'scope'
  submittedScope = content
  draft.value = content
  void send()
}
function submitAml(content: string) {
  if (props.agentDisabled || busy.value || !sessionId.value || modelSelectionLocked.value) return
  draft.value = content
  void send()
}
async function fillScopeExample() {
  const previous = sessionId.value
  if (!previous || busy.value || modelSelectionLocked.value) return
  const scope = formatDiligenceRequest(workspaceDraft.value ?? blankDiligenceScope)
  const hasEdits = scope !== formatDiligenceRequest(blankDiligenceScope) || draft.value.trim() || selectedFileIds.value.length
  if (hasEdits && scope !== formatDiligenceRequest(exampleDiligenceScope)) {
    await newSession()
    if (!sessionId.value || sessionId.value === previous) return
  }
  workspaceDraft.value = { ...exampleDiligenceScope }
  pane.value = 'scope'
  uploadError.value = ''
}
function openReport(id: string) { reportId.value = id; pane.value = 'report' }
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
  <section class="conversation-page" :class="{ 'diligence-workspace': diligence, 'aml-workspace': aml }">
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
            <template #model><ModelSelector v-model="selectedModelId" custom :disabled="busy || modelSelectionLocked" /></template>
          </AmlConversationTools>
        </template>
      </AmlReviewWorkspace>
      <div v-else-if="chatProfile" class="chat-column" :class="{ 'is-empty': !diligence && !messages.length, 'diligence-column': diligence, 'diligence-scroll': showScope || report }">
        <nav v-if="diligence && sessionId && (messages.length || canStop)" class="diligence-nav" aria-label="尽调工作区">
          <button type="button" class="button" :aria-pressed="showScope" @click="openScope">调查范围</button>
          <button type="button" class="button" :aria-pressed="!showScope && !report" @click="pane = 'conversation'">会话记录</button>
          <button v-if="latestReport" type="button" class="button" :aria-pressed="!!report" @click="openReport(latestReport.message_id)">初筛底稿</button>
        </nav>
        <DueDiligenceReport v-if="report" :key="report.message_id" :markdown="report.content" />
        <div v-else-if="!diligence && !messages.length" class="chat-welcome">
          <div class="eyebrow"><component :is="chatProfile.icon" :size="21" aria-hidden="true" />{{ profile.name }}</div>
          <h1>{{ chatProfile.heading }}</h1>
          <p>{{ sessionId ? chatProfile.welcome : chatProfile.noSessionWelcome ?? chatProfile.welcome }}</p>
        </div>
        <template v-else-if="!showScope">
          <div class="dialogue-heading"><h1>{{ profile.name }}</h1><span class="muted small">已加载 {{ messages.length }} 条消息</span></div>
          <ConversationMessages :assistant-name="profile.name" :assistant-icon="chatProfile.icon" :session-id="sessionId" :earlier="hasEarlierMessages" :loading-earlier="loadingEarlier" @load-earlier="loadEarlierMessages" :messages="messages" :files="files" :busy="busy && !initializing && !uploading" :stage="activeRun?.stage ?? ''" :streaming-text="streamingText" :diligence="diligence"
            :supplement-message-id="followup?.message.message_id" :supplement-reason="followup?.reason" :supplement-disabled="agentDisabled || busy || modelSelectionLocked"
            @supplement="openSupplement" @preview="previewFile = $event" @open-report="openReport" />
        </template>
        <div class="input-dock">
          <ConversationNotices :deletion-error="deletionError" :pending-deletions="pendingDeletions" :can-delete="canDelete"
            :error="error" :retryable="retryable" @retry="retry" @retry-deletion="retryDeletion" />
          <template v-if="showScope">
            <div v-if="!sessionId && !initializing" class="diligence-start"><button class="button button-primary" type="button" @click="create">{{ profile.newLabel }}</button></div>
            <p v-if="canStop" class="working" role="status">{{ activeRun?.stage || '正在处理材料…' }}</p>
            <p v-else-if="activeRun?.status === 'cancelled' && activeRun.run_id === restoredRun" class="working" role="status">已停止，调查范围和材料已保留。</p>
            <div ref="supplementForm">
              <DueDiligenceForm :key="`${sessionId ?? 'empty'}:${pane === 'supplement'}`" v-model:scope="workspaceDraft" v-model:selected-ids="selectedFileIds"
                :files="files" :uploading="uploading" :supplement="pane === 'supplement'" :supplement-reason="supplementReason"
                :disabled="agentDisabled || busy || !sessionId || modelSelectionLocked" :can-stop="canStop" :upload-error="uploadError"
                @preview="previewFile = $event" @submit="submitScope" @attach="fileInput?.click()" @stop="stop" @example="fillScopeExample">
                <template #materials>
                  <details v-if="availableMaterials.length" class="diligence-library">
                    <summary>选择已上传材料</summary>
                    <button v-for="file in availableMaterials" :key="file.file_id" class="text-button" type="button"
                      :disabled="busy || modelSelectionLocked || selectedFileIds.length >= CONVERSATION_FILE_LIMIT" @click="addMaterial(file.file_id)">{{ file.original_name }}</button>
                  </details>
                </template>
                <template #model><ModelSelector v-model="selectedModelId" custom :disabled="busy || modelSelectionLocked || !sessionId" /></template>
              </DueDiligenceForm>
            </div>
          </template>
          <ConversationComposer v-else-if="!report" v-model="draft" :placeholder="sessionId ? chatProfile.composerPlaceholder : chatProfile.disabledPlaceholder" :disabled="agentDisabled || busy || !sessionId || (diligence && modelSelectionLocked)" :has-attachments="selectedFileIds.length > 0"
            :can-stop="canStop"
            @send="send" @attach="fileInput?.click()" @stop="stop">
            <p v-if="diligence && uploadError" class="field-error" role="alert">{{ uploadError }}</p>
            <ConversationAttachments v-model:selected-ids="selectedFileIds" :files="files" :uploading="uploading" :disabled="busy || (diligence && modelSelectionLocked)" @preview="previewFile = $event" />
            <template #model><ModelSelector v-model="selectedModelId" :custom="diligence" :disabled="busy || modelSelectionLocked" /></template>
          </ConversationComposer>
          <p v-if="initializing" class="input-note" role="status">正在连接会话…</p>
          <p v-else class="input-note">{{ chatProfile.inputNote }}</p>
        </div>
        <div v-if="chatProfile.prompts.length && !messages.length && (sessionId || chatProfile.noSessionWelcome)" class="prompts">
          <button v-for="prompt in chatProfile.prompts" :key="prompt.label" class="prompt" type="button" :disabled="busy || !sessionId" @click="draft = prompt.text">{{ prompt.label }}<ArrowUpRight :size="14" aria-hidden="true" /></button>
        </div>
      </div>
      <input ref="fileInput" hidden type="file" :accept="profile.accept" :multiple="multipleFiles" @change="attach" />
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
