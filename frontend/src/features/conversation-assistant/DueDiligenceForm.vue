<script setup lang="ts">
import { computed, nextTick, ref, useId } from 'vue'
import { ArrowRight, CircleAlert, Plus, Square } from '@lucide/vue'
import ConversationAttachments from './ConversationAttachments.vue'
import {
  blankDiligenceScope, blankSupplementScope, diligenceFieldErrors, diligenceTimezones, formatDiligenceRequest, validDiligenceDate,
  type DueDiligenceScope,
} from './dueDiligenceScope'
import type { FileView } from './types'

const props = defineProps<{
  scope: DueDiligenceScope | null; files: FileView[]; selectedIds: string[]; disabled: boolean; canStop: boolean
  uploading?: boolean; uploadError?: string; supplement?: boolean; supplementReason?: string
}>()
const emit = defineEmits<{
  'update:selectedIds': [ids: string[]]; preview: [file: FileView]
  'update:scope': [scope: DueDiligenceScope]; submit: [content: string]; attach: []; stop: []; example: []
}>()
const id = useId()
const form = ref<HTMLFormElement>()
const submitted = ref(false)
const values = computed(() => props.scope ?? (props.supplement ? blankSupplementScope : blankDiligenceScope))
const errors = computed(() => diligenceFieldErrors(values.value, props.supplement))
const selectedFiles = computed(() => props.files.filter(file => props.selectedIds.includes(file.file_id)))
const dateErrors = computed(() => Object.fromEntries(selectedFiles.value.map(file => {
  const date = values.value.availableDates?.[file.file_id]?.trim()
  if (!date) return [file.file_id, '']
  if (!validDiligenceDate(date)) return [file.file_id, '请输入有效的可用日期，格式为 YYYY-MM-DD。']
  const duplicate = selectedFiles.value.some(other => other.file_id !== file.file_id && other.original_name === file.original_name)
  return [file.file_id, duplicate ? '请只保留一份同名材料，以便确认日期。' : '']
})))
const fields = [
  { key: 'entity', label: '企业法定名称', hint: '输入企业登记全称', limit: 300 },
  { key: 'jurisdiction', label: '注册辖区', hint: '例如：中国大陆 · 上海市', limit: 300 },
  { key: 'asOf', label: '调查截止日', hint: 'YYYY-MM-DD', limit: 10 },
] as const
const categories = [
  { value: '公开', label: '公开资料' }, { value: '合成', label: '合成资料' },
  { value: '公开及合成', label: '公开与合成资料' },
] as const
const missingMaterials = computed(() => !props.supplement && !props.selectedIds.length)
const request = computed(() => formatDiligenceRequest(values.value, selectedFiles.value, props.supplement))
const missingSupplement = computed(() => props.supplement && !props.selectedIds.length && request.value === '补充尽调。')
const materialError = computed(() => props.uploadError || (submitted.value && missingMaterials.value ? '请至少选择一份 PDF 或 XLSX 材料。' : ''))
const invalidCount = computed(() => Object.values(errors.value).filter(Boolean).length +
  Object.values(dateErrors.value).filter(Boolean).length + Number(missingMaterials.value) + Number(missingSupplement.value))

function update<Key extends keyof DueDiligenceScope>(key: Key, value: DueDiligenceScope[Key]) {
  emit('update:scope', { ...values.value, [key]: value })
}
function updateDate(id: string, value: string) {
  update('availableDates', { ...values.value.availableDates, [id]: value })
}
function fillExample() {
  submitted.value = false
  emit('example')
}
async function submit() {
  if (props.disabled) return
  submitted.value = true
  if (invalidCount.value) {
    await nextTick()
    form.value?.querySelector<HTMLElement>('[aria-invalid="true"], .diligence-submit-error')?.focus()
    return
  }
  emit('submit', request.value)
}
</script>

<template>
  <form ref="form" class="diligence-form" novalidate @submit.prevent="submit">
    <p class="visually-hidden" role="status">{{ submitted && invalidCount ? `有 ${invalidCount} 项需要检查。` : '' }}</p>
    <header class="diligence-heading">
      <div>
        <h1 :tabindex="supplement ? -1 : undefined">{{ supplement ? '补充调查信息' : '发起尽职调查' }}</h1>
        <p class="muted">{{ supplement ? '只需补充或修正待确认的信息。' : '填写调查范围并添加材料，生成可追溯到原件位置的初筛底稿。' }}</p>
      </div>
      <button v-if="!supplement" class="button" type="button" :disabled="disabled" @click="fillExample">填入合成示例</button>
    </header>
    <p v-if="supplement && supplementReason" class="diligence-followup">
      <CircleAlert :size="18" aria-hidden="true" />{{ supplementReason }}
    </p>
    <p v-if="submitted && missingSupplement" class="field-error diligence-submit-error" tabindex="-1">请填写一项补充信息或选择材料。</p>
    <div class="diligence-layout">
      <section class="diligence-panel" :aria-labelledby="`${id}-scope`">
        <h2 :id="`${id}-scope`">调查范围</h2>
        <div class="diligence-fields">
          <div v-for="field in fields" :key="field.key" class="diligence-field">
            <label :for="`${id}-${field.key}`">{{ field.label }} <span v-if="!supplement" class="diligence-required" aria-hidden="true">*</span></label>
            <input :id="`${id}-${field.key}`" :name="field.key" :value="values[field.key]" :placeholder="field.hint"
              :maxlength="field.limit" :disabled="disabled" :required="!supplement" autocomplete="off"
              :aria-invalid="submitted && !!errors[field.key] || undefined"
              :aria-describedby="submitted && errors[field.key] ? `${id}-${field.key}-error` : undefined"
              @input="update(field.key, ($event.target as HTMLInputElement).value)">
            <p v-if="submitted && errors[field.key]" :id="`${id}-${field.key}-error`" class="field-error diligence-field-error"><CircleAlert :size="14" aria-hidden="true" />{{ errors[field.key] }}</p>
          </div>
          <fieldset class="diligence-field" :disabled="disabled">
            <legend>时区</legend>
            <div class="diligence-options">
              <label v-for="zone in diligenceTimezones" :key="zone.value"><input type="radio" :name="`${id}-timezone`" :value="zone.value" :checked="values.timezone === zone.value" @change="update('timezone', zone.value)"><span>{{ zone.label }}</span></label>
            </div>
          </fieldset>
          <div class="diligence-field diligence-wide">
            <label :for="`${id}-identifier`">企业标识（可选）</label>
            <input :id="`${id}-identifier`" :value="values.identifier" :disabled="disabled" maxlength="150" autocomplete="off"
              placeholder="例如：企业注册编号" @input="update('identifier', ($event.target as HTMLInputElement).value)">
          </div>
          <div class="diligence-field diligence-wide">
            <label :for="`${id}-purpose`">调查目的 <span v-if="!supplement" class="diligence-required" aria-hidden="true">*</span></label>
            <textarea :id="`${id}-purpose`" :value="values.purpose" :disabled="disabled" :required="!supplement" maxlength="300" rows="2"
              :aria-invalid="submitted && !!errors.purpose || undefined" :aria-describedby="submitted && errors.purpose ? `${id}-purpose-error` : undefined"
              placeholder="例如：核对经营和财务披露，记录待复核事项。" @input="update('purpose', ($event.target as HTMLTextAreaElement).value)"></textarea>
            <p v-if="submitted && errors.purpose" :id="`${id}-purpose-error`" class="field-error diligence-field-error"><CircleAlert :size="14" aria-hidden="true" />{{ errors.purpose }}</p>
          </div>
          <fieldset class="diligence-field diligence-wide" :disabled="disabled">
            <legend>材料类别</legend>
            <div class="diligence-options">
              <label v-for="category in categories" :key="category.value"><input type="radio" :name="`${id}-category`" :value="category.value" :checked="values.category === category.value" @change="update('category', category.value)"><span>{{ category.label }}</span></label>
            </div>
          </fieldset>
        </div>
      </section>
      <section class="diligence-panel diligence-materials" :aria-labelledby="`${id}-materials`">
        <h2 :id="`${id}-materials`">调查材料</h2>
        <p class="muted small" :id="`${id}-formats`">支持 PDF、XLSX，每轮最多选 8 份。</p>
        <p v-if="selectedFiles.length" :id="`${id}-date-hint`" class="muted small">若原件没有披露或签发日期，可填写你确认的可用日期。</p>
        <ConversationAttachments :selected-ids="selectedIds" :files="files" :uploading="uploading" :disabled="disabled"
          @update:selected-ids="emit('update:selectedIds', $event)" @preview="emit('preview', $event)">
          <template #file-details="{ file }">
            <div v-if="selectedFiles.some(item => item.file_id === file.file_id)" class="diligence-field diligence-material-date">
              <label :for="`${id}-available-${file.file_id}`">材料可用日期（可选）</label>
              <input :id="`${id}-available-${file.file_id}`" :value="values.availableDates?.[file.file_id]" :disabled="disabled"
                maxlength="10" autocomplete="off" placeholder="YYYY-MM-DD"
                :aria-label="`${file.original_name} 可用日期（可选）`"
                :aria-invalid="submitted && !!dateErrors[file.file_id] || undefined"
                :aria-describedby="submitted && dateErrors[file.file_id] ? `${id}-date-hint ${id}-date-error-${file.file_id}` : `${id}-date-hint`"
                @input="updateDate(file.file_id, ($event.target as HTMLInputElement).value)">
              <p v-if="submitted && dateErrors[file.file_id]" :id="`${id}-date-error-${file.file_id}`" class="field-error diligence-field-error">
                <CircleAlert :size="14" aria-hidden="true" />{{ dateErrors[file.file_id] }}
              </p>
            </div>
          </template>
        </ConversationAttachments>
        <slot name="materials" />
        <button type="button" class="button diligence-file-button" :disabled="disabled"
          :aria-invalid="!!materialError || undefined" :aria-describedby="materialError ? `${id}-formats ${id}-materials-error` : `${id}-formats`" @click="emit('attach')"><Plus :size="16" aria-hidden="true" />选择材料</button>
        <p v-if="materialError" :id="`${id}-materials-error`" class="field-error diligence-field-error" :role="uploadError ? 'alert' : undefined"><CircleAlert :size="14" aria-hidden="true" />{{ materialError }}</p>
      </section>
    </div>
    <div class="diligence-actions">
      <p class="muted small" role="status">{{ selectedIds.length ? `已选择 ${selectedIds.length} 份材料` : '尚未选择材料' }}</p>
      <slot name="model" />
      <button v-if="canStop" class="button button-danger" type="button" @click="emit('stop')"><Square :size="16" aria-hidden="true" />停止处理</button>
      <button v-else class="button button-primary" type="submit" :disabled="disabled">{{ supplement ? '提交补充信息' : '发起尽调' }}<ArrowRight :size="17" aria-hidden="true" /></button>
    </div>
  </form>
</template>
