<script setup lang="ts">
import { computed, onDeactivated, ref } from 'vue'
import { ArrowLeftRight, ChevronDown, CircleMinus, FileText, Plus } from '@lucide/vue'
import CaseDialog from './CaseDialog.vue'
import MaterialCheckCard from './MaterialCheckCard.vue'
import MaterialPreview from './MaterialPreview.vue'
import * as api from './api'
import { useCaseDownload } from './useCaseDownload'
import { methods, materialAccept, materialLimits, statuses, type CaseView, type Evidence, type Material, type FailedUpload } from './types'

const props = defineProps<{ record: CaseView; disabled: boolean; failed: FailedUpload[] }>()
const emit = defineEmits<{
  upload: [files: File[], replaces?: string]; retryUpload: [item: FailedUpload]; retry: [ids: string[]]
  change: [id: string, update: { type_id: string } | { included: false }]
}>()
const root = ref<HTMLElement>()
const input = ref<HTMLInputElement>()
const supplement = ref<HTMLButtonElement>()
const replacement = ref<string>()
const category = ref<Material>()
const search = ref('')
const shown = ref<Material>()
const { downloading, downloadError, download } = useCaseDownload(() => props.record.id)
const included = computed(() => props.record.materials.filter(item => item.included))
const extraction = computed(() => {
  const byMaterial = new Map<string, Evidence[]>()
  for (const item of props.record.evidence) {
    const rows = byMaterial.get(item.material_id) ?? []
    rows.push(item)
    byMaterial.set(item.material_id, rows)
  }
  return byMaterial
})
const partialReads = computed(() => new Set(props.record.issues.filter(issue => issue.code === 'PARTIAL_MATERIAL').map(issue => issue.material_id)))
const batchRetryIds = computed(() => included.value.filter(material =>
  !!material.error || material.status === 'failed' || (material.status === 'review' &&
    (partialReads.value.has(material.id) || !extraction.value.get(material.id)?.some(item => item.field_key)))
).map(material => material.id))
const selectableOrder = computed(() => new Map(props.record.selectable_material_types?.map((id, index) => [id, index])))
const categories = computed(() => {
  const order = selectableOrder.value
  const keyword = search.value.trim().toLowerCase()
  return Object.entries(props.record.material_types ?? {})
    .filter(([id, label]) => (id + label).toLowerCase().includes(keyword))
    .sort(([a], [b]) => (order.get(a) ?? order.size) - (order.get(b) ?? order.size))
})
onDeactivated(() => { shown.value = undefined; category.value = undefined })

function focusMaterial(id?: string) {
  const file = id && Array.from(root.value?.querySelectorAll<HTMLButtonElement>('[data-material-id]') ?? [])
    .find(button => button.dataset.materialId === id)
  const target = file || supplement.value
  target?.focus()
}
function openCategory(id: string) {
  if (props.disabled) return
  category.value = included.value.find(material => material.id === id)
  search.value = ''
}
function openMaterial(id: string) {
  shown.value = included.value.find(material => material.id === id)
}
defineExpose({ focusMaterial, openCategory, openMaterial })

function canRetry(material: Material) {
  return ['failed', 'review', 'complete'].includes(material.status)
}
function readNote(material: Material) {
  if (material.error === 'DUE_DILIGENCE_EXTRACTION_FAILED') return '已读取原件文字，模型提取失败。可重试识别。'
  if (material.error || material.status === 'failed') return '暂未能读取该材料。'
  if (partialReads.value.has(material.id)) return '部分页面未能读取。'
  if (canRetry(material) && material.has_recognized_text === false) return '本轮未识别到可读文字。'
  if (material.status === 'review' && material.has_recognized_text && !extraction.value.has(material.id)) return '已读取原件文字，本轮未提取到可用字段。'
  return ''
}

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
  if (!selectableOrder.value.has(type_id)) return
  const material = category.value
  category.value = undefined
  if (material && (!material.type_manual || type_id !== material.type_id)) emit('change', material.id, { type_id })
}
</script>

<template>
  <section ref="root" class="dd-card" aria-label="材料清单">
    <div class="dd-card-title">
      <div><h2>材料清单</h2><p class="muted small">{{ included.length }} 份参与识别</p></div>
      <div class="dd-actions">
        <button v-if="batchRetryIds.length > 1" type="button" class="button" :disabled="disabled"
          @click="emit('retry', batchRetryIds)">批量重试识别（{{ batchRetryIds.length }} 份）</button>
        <button ref="supplement" type="button" class="button" :disabled="disabled" @click="pick()"><Plus :size="16" aria-hidden="true" />补充材料</button>
      </div>
    </div>
    <p class="muted small">{{ materialLimits }}</p>
    <input ref="input" type="file" multiple hidden :accept="materialAccept" :disabled="disabled" @change="upload" />
    <div v-for="(row, index) in failed" :key="index" class="dd-row" role="alert"><strong>{{ row.file.name }}</strong>
      <p class="field-error">{{ row.message }}</p><button class="text-button" :disabled="disabled" @click="emit('retryUpload', row)">重试上传</button></div>
    <p v-if="!included.length" class="muted">请补充本次需要识别的材料。</p>
    <article v-for="m in included" :key="m.id" class="dd-row dd-material-row">
      <div class="dd-material-name">
        <button type="button" class="text-button" :data-material-id="m.id" @click="openMaterial(m.id)"><FileText :size="15" aria-hidden="true" />{{ m.file_name }}</button>
        <p class="small muted">{{ (m.size_bytes / 1024).toFixed(1) }} KiB · {{ statuses[m.status] ?? m.status }}</p>
      </div>
      <div class="dd-material-tools">
        <button type="button" class="button" :disabled="disabled" aria-haspopup="dialog"
          @click="openCategory(m.id)">{{ m.type_id && m.type_id !== 'M99' ? record.material_types?.[m.type_id] ?? m.type_id : '未分类' }}<ChevronDown :size="14" aria-hidden="true" /></button>
        <button v-if="canRetry(m)" type="button" class="button" :disabled="disabled"
          :aria-label="`重试识别 ${m.file_name}`" @click="emit('retry', [m.id])">重试识别</button>
        <button type="button" class="icon-button" :disabled="disabled" :aria-label="`替换 ${m.file_name}`" title="替换原件" @click="pick(m.id)"><ArrowLeftRight :size="17" aria-hidden="true" /></button>
        <button type="button" class="icon-button" :disabled="disabled" :aria-label="`移除 ${m.file_name}`" title="移出本次识别" @click="emit('change', m.id, { included: false })"><CircleMinus :size="17" aria-hidden="true" /></button>
      </div>
      <div v-if="m.methods" class="dd-material-detail small muted">
        <span v-for="(count, method) in m.methods" :key="method">{{ methods[method] }} {{ count }} {{ m.suffix === 'pdf' ? '页' : '块' }} · </span>
        {{ m.extracted }} 条证据 · {{ m.unreadable }} 处未读全
      </div>
      <p v-if="m.error && m.status === 'complete'" class="field-error dd-material-detail">本次识别失败，保留了上次结果。请重试。</p>
      <p v-else-if="readNote(m)" class="muted small dd-material-detail">{{ readNote(m) }}</p>
      <MaterialCheckCard v-if="extraction.has(m.id)" class="dd-material-detail" :evidence="extraction.get(m.id) ?? []" />
    </article>
    <CaseDialog v-if="shown" title="材料预览" wide @close="shown = undefined">
      <div class="dd-card-title"><strong>{{ shown.file_name }}</strong>
        <button type="button" class="button" :disabled="downloading" @click="download(shown.file_name, signal => api.original(record.id, shown!.id, signal))">下载原件</button>
      </div>
      <p v-if="downloadError" class="field-error" role="alert">{{ downloadError }}</p>
      <MaterialPreview :case-id="record.id" :material="shown" />
    </CaseDialog>
    <CaseDialog v-if="category" class="dd-category-dialog" title="选择材料分类" @close="category = undefined">
      <p class="muted">{{ category.file_name }}</p>
      <label class="dd-picker-label">查找分类<input v-model="search" placeholder="名称或编号" autofocus /></label>
      <div v-if="categories.length" class="dd-category-options">
        <button v-for="[code, label] in categories" :key="code" type="button" class="button"
          :aria-pressed="category.type_id === code" :disabled="disabled || !selectableOrder.has(code)"
          @click="chooseType(code)">{{ label }}</button>
      </div>
      <p v-else class="muted">没有匹配的分类。</p>
      <p v-if="categories.length" class="muted small">灰色分类暂不可手动选择。</p>
    </CaseDialog>
  </section>
</template>
