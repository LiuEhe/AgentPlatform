<script setup lang="ts">
import { computed } from 'vue'
import { fieldLabel, statuses, type CaseView, type Material, type ReviewIssue } from './types'

const props = defineProps<{
  record: CaseView
  material: Material
  issues: ReviewIssue[]
  disabled: boolean
  downloading: boolean
  downloadError: string
}>()
const emit = defineEmits<{ replace: []; retry: []; manage: []; supplement: []; download: [] }>()
const evidence = computed(() => props.record.evidence.filter(item => item.material_id === props.material.id))
const isIdentity = computed(() => props.material.type_id === 'M05')
const title = computed(() => {
  if (isIdentity.value) return '实际控制人身份证明'
  return props.record.material_types?.[props.material.type_id ?? ''] || '材料检查'
})
const fields = computed(() => evidence.value.flatMap(item => {
  const key = item.field_key || (isIdentity.value && item.source_field === '姓名' ? '姓名' : '')
  return key && item.value ? [{ id: item.evidence_id, label: fieldLabel(key), value: item.value, locator: item.locator }] : []
}))
const hasIssue = (code: string) => props.issues.some(issue => issue.code === code)
const notes = computed(() => [...new Set(props.issues.map(issue => issue.message))])
const check = computed(() => {
  const { material, record } = props
  if (material.status === 'failed') return {
    status: '识别失败',
    result: '本轮未能读取这份材料。',
    next: '先重试识别。如果仍然失败，请替换原件。',
    action: 'retry',
  } as const
  if (props.issues.length && material.suffix === 'jpg' && material.has_recognized_text === false) return {
    status: '未读到文字',
    result: '本轮未识别到可读文字。',
    next: '请替换为文字完整、清晰的原件，或用当前文件重试识别。',
    action: 'replace',
  } as const
  if (isIdentity.value && hasIssue('SUBJECT_MISMATCH') && !record.fields['实际控制人']?.evidence_ids.length &&
      evidence.value.some(item => item.source_field === '姓名' && item.value) &&
      !evidence.value.some(item => item.mixed_subjects)) return {
    status: '缺少归属依据',
    result: '已识别到证件姓名，缺少能确认其为本企业实际控制人的依据。',
    next: '补充能明确实际控制人姓名的公司章程或企业资料。',
    action: 'supplement',
  } as const
  if (hasIssue('SUBJECT_MISMATCH')) return {
    status: '待核对主体',
    result: '材料主体核对未通过。',
    next: '核对建档企业、材料分类和证据中的主体。若上传了其他主体的材料，请替换原件。',
    action: 'manage',
  } as const
  if (isIdentity.value && (hasIssue('MATERIAL_INCOMPLETE') || hasIssue('MATERIAL_UNVERIFIED') || hasIssue('SUBJECT_UNVERIFIED'))) return {
    status: '身份信息待核验',
    result: '本轮尚未取得可核验的身份信息。',
    next: '检查姓名和证件号码是否完整清晰。原件清晰时，可检查材料分类后重试识别。',
    action: 'replace',
  } as const
  if (props.issues.length) return {
    status: '需检查',
    result: notes.value.join(' '),
    next: '按提示核对内容、分类或补充相关材料。',
    action: 'manage',
  } as const
  return {
    status: statuses[material.status] ?? '已上传',
    result: material.status === 'pending' || material.status === 'processing' ? '识别结束后可查看检查结果。' : '本轮未发现需要处理的材料问题。',
    next: '',
    action: undefined,
  } as const
})
</script>

<template>
  <section class="dd-card dd-material-check" aria-label="材料检查">
    <div class="dd-card-title"><h2>{{ title }}</h2><span class="dd-status">{{ check.status }}</span></div>
    <p class="muted small">{{ material.file_name }}</p>
    <p>{{ check.result }}</p>
    <div v-if="check.next" class="dd-material-next">
      <strong>下一步</strong>
      <p class="muted">{{ check.next }}</p>
    </div>
    <div class="dd-actions">
      <button v-if="check.action === 'supplement'" class="button button-primary" type="button" :disabled="disabled" @click="emit('supplement')">补充实控人资料</button>
      <button v-if="check.action === 'manage'" class="button button-primary" type="button" @click="emit('manage')">核对材料</button>
      <button class="button" :class="{ 'button-primary': check.action === 'replace' }" type="button"
        :disabled="disabled" @click="emit('replace')">替换原件</button>
      <button v-if="check.action === 'retry' || check.action === 'replace'" class="button" :class="{ 'button-primary': check.action === 'retry' }"
        type="button" :disabled="disabled" @click="emit('retry')">重试识别</button>
      <button class="text-button" type="button" :disabled="downloading" @click="emit('download')">下载原件</button>
    </div>
    <p v-if="downloadError" class="field-error" role="alert">{{ downloadError }}</p>
    <details v-if="fields.length" class="dd-read-fields">
      <summary class="disclosure-label">本轮已提取字段（{{ fields.length }}）</summary>
      <dl v-for="item in fields" :key="item.id">
        <dt>{{ item.label }} <small class="muted">{{ item.locator }}</small></dt><dd>{{ item.value }}</dd>
      </dl>
    </details>
  </section>
</template>
