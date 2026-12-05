<script setup lang="ts">
import { computed, onBeforeUnmount, onDeactivated, ref } from 'vue'
import { ArrowLeftRight, ChevronDown, CircleMinus, FileText, Plus, RotateCcw } from '@lucide/vue'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import CaseDialog from './CaseDialog.vue'
import * as api from './api'
import { useCaseDownload } from './useCaseDownload'
import { errorMessage, materialAccept, materialLimits, statuses, type CaseView, type Material, type Preview, type FailedUpload } from './types'

const props = defineProps<{ record: CaseView; disabled: boolean; failed: FailedUpload[] }>()
const emit = defineEmits<{
  upload: [files: File[], replaces?: string]; retryUpload: [item: FailedUpload]; retry: [id: string]
  change: [id: string, update: { type_id: string } | { included: boolean }]
}>()
const root = ref<HTMLElement>()
const input = ref<HTMLInputElement>()
const supplement = ref<HTMLButtonElement>()
const replacement = ref<string>()
const category = ref<Material>()
const removal = ref<Material>()
const search = ref('')
const shown = ref<Material>()
const preview = ref<Preview>()
const image = ref('')
const previewError = ref('')
const showExcluded = ref(false)
const { downloading, downloadError, download } = useCaseDownload(() => props.record.id)
const included = computed(() => props.record.materials.filter(item => item.included))
const excluded = computed(() => props.record.materials.filter(item => !item.included))
const visible = computed(() => showExcluded.value ? [...included.value, ...excluded.value] : included.value)
const categories = computed(() => Object.entries(props.record.material_types ?? {}).filter(([id, label]) =>
  (id + label).toLowerCase().includes(search.value.trim().toLowerCase())))
let controller: AbortController | undefined

function resetPreview() {
  controller?.abort()
  if (image.value) URL.revokeObjectURL(image.value)
  image.value = ''
  preview.value = undefined
  previewError.value = ''
}
function closePreview() {
  resetPreview()
  shown.value = undefined
}
function resetDialogs() { closePreview(); category.value = undefined; removal.value = undefined }
onBeforeUnmount(resetDialogs)
onDeactivated(resetDialogs)

function focusMaterial(id?: string) {
  const file = id && Array.from(root.value?.querySelectorAll<HTMLButtonElement>('[data-material-id]') ?? [])
    .find(button => button.dataset.materialId === id)
  const target = file || supplement.value
  target?.focus()
}
defineExpose({ focusMaterial })

function pick(id?: string) {
  replacement.value = id
  if (input.value) { input.value.multiple = !id; input.value.click() }
}
function upload(event: Event) {
  const picker = event.target as HTMLInputElement
  const files = Array.from(picker.files ?? [])
  picker.value = ''
  if (files.length) emit('upload', files, replacement.value)
  replacement.value = undefined
}
function chooseType(type_id: string) {
  const material = category.value
  category.value = undefined
  if (material && type_id !== material.type_id) emit('change', material.id, { type_id })
}
function remove() {
  if (removal.value) emit('change', removal.value.id, { included: false })
  removal.value = undefined
}
async function inspect(material: Material) {
  resetPreview()
  shown.value = material
  const request = new AbortController()
  controller = request
  try {
    if (material.suffix === 'jpg') {
      const blob = await api.original(props.record.id, material.id, request.signal)
      if (!request.signal.aborted) image.value = URL.createObjectURL(new Blob([blob], { type: 'image/jpeg' }))
    } else {
      const result = await api.previewMaterial(props.record.id, material.id, request.signal)
      if (!request.signal.aborted) preview.value = result
    }
  } catch (reason) { if (!request.signal.aborted) previewError.value = errorMessage(reason) }
}
</script>

<template>
  <section ref="root" class="dd-card" aria-label="材料清单">
    <div class="dd-card-title">
      <div><h2>材料清单</h2><p class="muted small">{{ included.length }} 份参与识别 · {{ record.materials.length }} / 64 件</p></div>
      <button ref="supplement" type="button" class="button" :disabled="disabled" @click="pick()"><Plus :size="16" aria-hidden="true" />补充材料</button>
    </div>
    <p class="muted small">{{ materialLimits }}</p>
    <input ref="input" type="file" multiple hidden :accept="materialAccept" :disabled="disabled" @change="upload" />
    <div v-for="(row, index) in failed" :key="index" class="dd-row" role="alert"><strong>{{ row.file.name }}</strong>
      <p class="field-error">{{ row.message }}</p><button class="text-button" :disabled="disabled" @click="emit('retryUpload', row)">重试上传</button></div>
    <p v-if="!included.length" class="muted">请补充本次需要识别的材料。</p>
    <button v-if="excluded.length" type="button" class="text-button dd-excluded-toggle" :aria-expanded="showExcluded"
      @click="showExcluded = !showExcluded">{{ showExcluded ? '收起已移出材料' : `查看已移出材料（${excluded.length}）` }}</button>
    <article v-for="m in visible" :key="m.id" class="dd-row dd-material-row">
      <div class="dd-material-name">
        <button type="button" class="text-button" :data-material-id="m.id" @click="inspect(m)"><FileText :size="15" aria-hidden="true" />{{ m.file_name }}</button>
        <p class="small muted">{{ (m.size_bytes / 1024).toFixed(1) }} KiB · {{ m.included ? statuses[m.status] ?? m.status : '已移出' }}</p>
      </div>
      <div class="dd-material-tools">
        <template v-if="m.included">
          <button type="button" class="button" :disabled="disabled" aria-haspopup="dialog"
            @click="category = m; search = ''">{{ m.type_id ? record.material_types?.[m.type_id] ?? m.type_id : '待分类' }}<ChevronDown :size="14" aria-hidden="true" /></button>
          <button type="button" class="icon-button" :disabled="disabled" :aria-label="`替换 ${m.file_name}`" title="替换原件" @click="pick(m.id)"><ArrowLeftRight :size="17" aria-hidden="true" /></button>
          <button type="button" class="icon-button" :disabled="disabled" :aria-label="`移除 ${m.file_name}`" title="移出本次识别" @click="removal = m"><CircleMinus :size="17" aria-hidden="true" /></button>
        </template>
        <button v-else type="button" class="icon-button" :disabled="disabled" :aria-label="`重新纳入 ${m.file_name}`" title="重新纳入" @click="emit('change', m.id, { included: true })"><RotateCcw :size="17" aria-hidden="true" /></button>
      </div>
      <p v-if="m.error" class="field-error dd-material-error">暂未能读取该材料。
        <button v-if="m.included && m.status === 'failed'" type="button" class="text-button" :disabled="disabled" @click="emit('retry', m.id)">重试识别</button>
      </p>
    </article>
    <CaseDialog v-if="shown" title="材料预览" wide @close="closePreview">
      <div class="dd-card-title"><strong>{{ shown.file_name }}</strong>
        <button type="button" class="button" :disabled="downloading" @click="download(shown.file_name, signal => api.original(record.id, shown!.id, signal))">下载原件</button>
      </div>
      <p v-if="downloadError" class="field-error" role="alert">{{ downloadError }}</p>
      <img v-if="image" class="dd-original-image" :src="image" :alt="shown.file_name" />
      <template v-else-if="preview">
        <div v-if="preview.blocks.length" class="dd-preview-blocks"><p v-for="(block, index) in preview.blocks" :key="index" class="dd-text"><b>{{ block.locator }}</b><br />{{ block.text }}</p></div>
        <p v-else class="muted">这份材料没有可显示的文字，请下载原件查看。</p>
      </template>
      <p v-else-if="previewError" class="field-error" role="alert">{{ previewError }} <button type="button" class="text-button" @click="inspect(shown)">重试预览</button></p>
      <p v-else class="muted" role="status">正在读取材料…</p>
    </CaseDialog>
    <CaseDialog v-if="category" title="选择材料分类" @close="category = undefined">
      <p class="muted">{{ category.file_name }}</p>
      <label class="dd-picker-label">查找分类<input v-model="search" placeholder="名称或编号" autofocus /></label>
      <div class="dd-category-options">
        <button v-for="[code, label] in categories" :key="code" type="button" class="button"
          :aria-pressed="category.type_id === code" :disabled="disabled" @click="chooseType(code)">{{ label }}</button>
        <p v-if="!categories.length" class="muted">没有匹配的分类。</p>
      </div>
    </CaseDialog>
    <ConfirmDialog :open="!!removal" title="移出本次识别？" :subject="removal?.file_name" confirm-label="确认移除"
      :confirm-disabled="disabled" @update:open="open => { if (!open) removal = undefined }" @confirm="remove">
      <p>本次识别将跳过这份材料，已归档的引用仍可追溯。</p>
    </ConfirmDialog>
  </section>
</template>
