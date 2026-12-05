<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import AppCheckbox from '../../../shared/components/AppCheckbox.vue'
import { fieldLabel, type CaseView, type FieldEdit, type Evidence } from './types'
const props = defineProps<{ record: CaseView; disabled: boolean; targetField?: string; save: (edit: FieldEdit) => Promise<boolean | undefined> }>()
const emit = defineEmits<{ evidence: [item: Evidence] }>()
const field = ref('')
const drafts = ref<Record<string, FieldEdit>>({})
const form = ref<HTMLFormElement>()
const validation = ref('')
const problemField = ref('')
const showOtherEvidence = ref(false)
const previewId = ref('')
const sources: Record<string, string> = { local: '原件抽取', evidence: '原件抽取', model: '模型候选', manual: '人工核验' }
const keys = computed(() => Object.keys(props.record.fields))
const selected = computed(() => props.record.fields[field.value])
watch(keys, list => { if (!list.includes(field.value)) field.value = list[0] ?? '' }, { immediate: true })
watch(() => props.targetField, target => { if (target && keys.value.includes(target)) field.value = target }, { immediate: true })
async function openField(key: string) {
  if (!keys.value.includes(key)) return
  field.value = key
  await nextTick()
  form.value?.querySelector<HTMLElement>('[name="field_value"]')?.focus()
}
defineExpose({ openField })
const edit = computed(() => drafts.value[field.value] ?? {
  field_key: field.value, value: selected.value?.value ?? '', reason: '', evidence_ids: [...selected.value?.evidence_ids ?? []],
})
function isRelated(item: Evidence) {
  return item.field_key === field.value || edit.value.evidence_ids.includes(item.evidence_id)
}
const relatedEvidence = computed(() => props.record.evidence.filter(isRelated))
const otherEvidence = computed(() => props.record.evidence.filter(item => !isRelated(item)))
const visibleEvidence = computed(() => showOtherEvidence.value ? [...relatedEvidence.value, ...otherEvidence.value] : relatedEvidence.value)
const currentEvidence = computed(() => visibleEvidence.value.find(item => item.evidence_id === previewId.value) ?? visibleEvidence.value[0])
watch(field, () => { validation.value = ''; problemField.value = ''; showOtherEvidence.value = false; previewId.value = '' })
function change(update: Partial<FieldEdit>) { drafts.value[field.value] = { ...edit.value, ...update } }
function selectEvidence(id: string, checked: boolean) {
  change({ evidence_ids: checked ? [...new Set([...edit.value.evidence_ids, id])] : edit.value.evidence_ids.filter(i => i !== id) })
}
async function submitReview() {
  const value = edit.value
  if (!value.value.trim() || !value.reason.trim() || !value.evidence_ids.length) {
    problemField.value = !value.value.trim() ? 'field_value' : !value.reason.trim() ? 'reason' : 'evidence'
    validation.value = { field_value: '请填写核验值。', reason: '请记录核验理由。', evidence: '请选择至少一条证据。' }[problemField.value] ?? ''
    await nextTick()
    const target = form.value?.querySelector<HTMLElement>('[name="' + problemField.value + '"]')
    if (target) target.focus()
    else form.value?.querySelector<HTMLElement>('[data-other-evidence]')?.focus()
    return
  }
  if (await props.save({ ...value, value: value.value.trim(), reason: value.reason.trim() })) {
    delete drafts.value[value.field_key]
    validation.value = ''
    problemField.value = ''
  }
}
</script>
<template>
  <section class="dd-card">
    <h2>{{ selected ? '核验' + fieldLabel(field) : '审稿字段' }}</h2>
    <p v-if="!keys.length" class="muted">当前材料尚未找到可核验字段，请补件后重新评估。</p>
    <template v-else>
      <div class="dd-field-list" aria-label="选择审稿字段"><button v-for="key in keys" :key="key" type="button"
        :aria-pressed="field === key" @click="field = key">{{ fieldLabel(key) }} · {{ record.fields[key]?.confirmed ? '已核验' : '待核验' }}</button></div>
      <div class="dd-field-inspection">
      <aside class="dd-current-evidence" aria-label="当前证据">
        <h3>当前证据</h3>
        <template v-if="currentEvidence">
          <p><strong>{{ currentEvidence.file_name }}</strong></p>
          <p class="muted small">{{ currentEvidence.locator }}</p>
          <p class="dd-text">{{ currentEvidence.text }}</p>
          <button type="button" class="text-button" @click="emit('evidence', currentEvidence)">放大证据</button>
        </template>
        <p v-else class="muted small">当前字段没有可比对的证据。</p>
      </aside>
      <form ref="form" class="dd-form" novalidate @submit.prevent="submitReview">
        <p v-if="selected" class="muted small">当前来源 · {{ sources[selected.source] ?? selected.source }}</p>
        <label for="dd-value">核验值</label>
        <textarea id="dd-value" name="field_value" :value="edit.value" rows="2" :disabled="disabled"
          :aria-describedby="problemField === 'field_value' ? 'dd-field-error' : undefined" @input="change({value: ($event.target as HTMLTextAreaElement).value})" />
        <label for="dd-reason">核验理由</label>
        <textarea id="dd-reason" name="reason" :value="edit.reason" rows="2" :disabled="disabled"
          placeholder="例如：与申请书第 1 页一致"
          :aria-describedby="problemField === 'reason' ? 'dd-field-error' : undefined" @input="change({reason: ($event.target as HTMLTextAreaElement).value})" />
        <fieldset :aria-describedby="problemField === 'evidence' ? 'dd-field-error' : undefined"><legend>引用证据</legend>
          <p v-if="!record.evidence.length" class="muted">尚无可引用的证据。</p>
          <p v-else-if="!visibleEvidence.length" class="muted small">当前字段没有直接关联的证据，可从其他证据中选取。</p>
          <div v-for="e in visibleEvidence" :key="e.evidence_id" class="dd-evidence-line">
            <AppCheckbox name="evidence" :disabled="disabled" :model-value="edit.evidence_ids.includes(e.evidence_id)"
              @update:model-value="selectEvidence(e.evidence_id, $event === true)">{{ e.file_name }} · {{ e.locator }}</AppCheckbox>
            <button type="button" class="text-button" :aria-pressed="currentEvidence?.evidence_id === e.evidence_id"
              @click="previewId = e.evidence_id">查看证据</button>
          </div>
          <button v-if="otherEvidence.length" type="button" class="text-button" data-other-evidence :aria-expanded="showOtherEvidence"
            @click="showOtherEvidence = !showOtherEvidence">{{ showOtherEvidence ? '收起其他证据' : `查看其他证据（${otherEvidence.length}）` }}</button>
        </fieldset>
        <p v-if="validation" id="dd-field-error" class="field-error" role="alert">{{ validation }}</p>
        <div class="dd-actions"><button class="button button-primary" :disabled="disabled">保存核验</button></div>
      </form>
      </div>
    </template>
  </section>
</template>
