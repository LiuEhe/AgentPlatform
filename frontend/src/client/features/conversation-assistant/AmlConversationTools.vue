<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Paperclip, Square } from '@lucide/vue'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import ConversationAttachments from './ConversationAttachments.vue'
import { readAmlReview } from './amlReviewReport'
import { CONVERSATION_FILE_LIMIT, type FileView, type MessageView } from './types'

const props = defineProps<{
  messages: MessageView[]
  files: FileView[]
  draft: string
  selectedIds: string[]
  disabled?: boolean
  canStop?: boolean
  uploadError?: string
}>()
const emit = defineEmits<{
  'update:draft': [value: string]; 'update:selectedIds': [ids: string[]]; submit: [value: string];
  attach: []; stop: []; preview: [file: FileView]; 'add-material': [id: string]
}>()
const customerField = ref<HTMLInputElement>()
const uploadButton = ref<HTMLButtonElement>()
const error = ref('')
const reviewAction = ref<'confirm' | 'return'>()
const review = computed(() => readAmlReview(props.messages, props.files, props.selectedIds))
const reviewId = computed(() => review.value.reviewId)
watch(reviewId, () => { reviewAction.value = undefined; error.value = '' })
const needsMaterials = computed(() => review.value.phase === 'supplement')
const finalized = computed(() => review.value.phase === 'final')
const ledger = (name: string) => /\.xlsx$/i.test(name)
const document = (name: string) => /\.(pdf|docx)$/i.test(name)
const selected = computed(() => props.files.filter(file => props.selectedIds.includes(file.file_id)))
const selectedDocuments = computed(() => selected.value.filter(file => document(file.original_name)))
const available = computed(() => props.files.filter(file =>
  (ledger(file.original_name) || document(file.original_name)) && !props.selectedIds.includes(file.file_id)))
const previousFiles = computed(() => props.messages.filter(message => message.role === 'user' && message.file_ids.length)
  .at(-1)?.file_ids.filter(id => props.files.some(file => file.file_id === id)) ?? [])
const primaryId = ref('')
const customerName = computed(() => {
  if (!props.draft.includes('\n')) return props.draft
  return props.draft.match(/^客户名称[：:](.*)$/m)?.[1] ?? ''
})
const reviewNote = computed(() => props.draft.includes('\n') ? props.draft.match(/^复核意见[：:](.*)$/m)?.[1] ?? '' : props.draft)

function usePrevious() {
  const ids = [...new Set([...props.selectedIds, ...previousFiles.value])]
  if (ids.length > CONVERSATION_FILE_LIMIT) {
    error.value = '材料超过单轮上限，请从已上传材料中逐一选择。'
    return
  }
  emit('update:selectedIds', ids)
  error.value = ''
}

function beginReview(action: 'confirm' | 'return') {
  reviewAction.value = action
  error.value = ''
}

function submit() {
  if (props.disabled || finalized.value) return
  error.value = ''
  if (reviewId.value) {
    if (!reviewAction.value) return
    if (props.selectedIds.length) {
      error.value = '请移除待发送材料后再提交人工复核。'
      return
    }
    const note = reviewNote.value.trim()
    if (reviewAction.value === 'return' && !note) return
    const action = reviewAction.value === 'return' ? '退回反洗钱审核' : '确认反洗钱审核'
    reviewAction.value = undefined
    emit('submit', action+'\n草稿运行ID：'+reviewId.value+'\n复核意见：'+note)
    return
  }
  if (selected.value.filter(file => ledger(file.original_name)).length !== 1 || !selectedDocuments.value.length) {
    error.value = '请选择一份 XLSX 流水和至少一份 PDF 或 DOCX 尽调材料。'
    uploadButton.value?.focus()
    return
  }
  if (selectedDocuments.value.length > 1 && !selectedDocuments.value.some(file => file.file_id === primaryId.value)) {
    error.value = '请从已选材料中指定主尽调表。'
    return
  }
  const name = customerName.value.trim()
  if (!needsMaterials.value && !name) {
    error.value = '请输入可疑客户姓名。'
    customerField.value?.focus()
    return
  }
  const lines = needsMaterials.value
    ? ['补充反洗钱审核', '材料类别：合成']
    : ['发起反洗钱审核', '材料类别：合成', '客户名称：'+name]
  if (selectedDocuments.value.length > 1) lines.push('尽调文件ID：'+primaryId.value)
  emit('submit', lines.join('\n'))
}
function updateText(event: Event) {
  error.value = ''
  emit('update:draft', (event.target as HTMLInputElement).value)
}
</script>

<template>
  <form v-if="!finalized" class="aml-card aml-form" :class="{ 'aml-review-dock': reviewId || canStop }"
    aria-label="反洗钱审核操作" novalidate @submit.prevent="submit">
    <div v-if="canStop" class="aml-review-actions">
      <span class="muted small" role="status">正在审核材料并整理报告</span>
      <button class="button" type="button" @click="emit('stop')"><Square :size="15" aria-hidden="true" />停止审核</button>
    </div>
    <template v-else-if="reviewId">
      <ConversationAttachments v-if="selectedIds.length" :selected-ids="selectedIds" :files="files" :disabled="disabled"
        @update:selected-ids="emit('update:selectedIds', $event)" @preview="emit('preview', $event)" />
      <div class="aml-review-actions">
        <span class="muted small">人工复核后可生成定稿。</span>
        <button class="button" type="button" :disabled="disabled || selectedIds.length > 0" @click="beginReview('return')">退回补查</button>
        <button class="button button-primary" type="button" :disabled="disabled || selectedIds.length > 0" @click="beginReview('confirm')">确认定稿</button>
      </div>
      <p v-if="selectedIds.length" class="small muted">移除本轮待发送材料后再提交人工复核。</p>
    </template>
    <template v-else>
      <div class="aml-intake">
        <h2>{{ needsMaterials ? '补充材料' : '材料与范围' }}</h2>
        <label v-if="!needsMaterials" class="aml-name" for="aml-customer">可疑客户姓名
          <input id="aml-customer" ref="customerField" type="text" :value="customerName" :disabled="disabled" maxlength="100"
            placeholder="请输入流水中的客户姓名" :aria-describedby="error ? 'aml-form-error' : undefined"
            :aria-invalid="Boolean(error && !customerName.trim())" @input="updateText">
        </label>
        <p v-else class="muted small">选齐原流水、主尽调表及补件后重新研判。</p>
      </div>
      <div v-if="available.length" class="aml-materials">
        <button v-if="previousFiles.some(id => !selectedIds.includes(id))" class="text-button" type="button" :disabled="disabled" @click="usePrevious">沿用上次材料</button>
        <details class="diligence-library">
          <summary class="disclosure-label">选择已上传材料</summary>
          <button v-for="file in available" :key="file.file_id" class="text-button" type="button"
            :disabled="disabled || selectedIds.length >= CONVERSATION_FILE_LIMIT" @click="emit('add-material', file.file_id)">{{ file.original_name }}</button>
        </details>
      </div>
      <div v-if="selectedDocuments.length > 1" class="aml-template-actions" role="group" aria-label="指定主尽调表">
        <span class="muted small">选择主尽调表</span>
        <button v-for="file in selectedDocuments" :key="file.file_id" class="button" type="button"
          :aria-pressed="primaryId === file.file_id" :disabled="disabled" @click="primaryId = file.file_id; error = ''">{{ file.original_name }}</button>
      </div>
      <div class="aml-intake-footer">
        <button ref="uploadButton" class="button" type="button" :disabled="disabled" @click="emit('attach')"><Paperclip :size="16" aria-hidden="true" />上传材料</button>
        <slot name="model" />
        <button class="button button-primary" type="submit" :disabled="disabled">{{ needsMaterials ? '提交补件' : '发起审核' }}</button>
      </div>
    </template>
    <p v-if="error || uploadError" id="aml-form-error" class="field-error" role="alert">{{ error || uploadError }}</p>
  </form>
  <ConfirmDialog v-if="reviewId" id="aml-review" :open="!!reviewAction"
    :title="reviewAction === 'return' ? '退回补查' : '确认当前草稿'"
    :confirm-label="reviewAction === 'return' ? '确认退回' : '确认并定稿'"
    :busy="disabled" :confirm-disabled="reviewAction === 'return' && !reviewNote.trim()"
    @update:open="open => { if (!open) reviewAction = undefined }" @confirm="submit">
    <label class="aml-name aml-dialog-note">{{ reviewAction === 'return' ? '退回原因（必填）' : '复核意见（可选）' }}
      <input type="text" :value="reviewNote" :disabled="disabled" maxlength="500" @input="updateText">
    </label>
  </ConfirmDialog>
</template>
