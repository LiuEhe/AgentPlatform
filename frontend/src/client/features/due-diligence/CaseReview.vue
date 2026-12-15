<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import AppCheckbox from '../../../shared/components/AppCheckbox.vue'
import { confirmableFieldEdit, evidenceForField, type ReviewItem } from './reviewChecklist'
import { type CaseView, type FieldEdit, type Evidence } from './types'

const props = defineProps<{ record: CaseView; item?: ReviewItem; disabled: boolean; edit?: FieldEdit }>()
const emit = defineEmits<{ evidence: [item: Evidence]; edit: [value: FieldEdit] }>()
const field = computed(() => props.item?.field ?? '')
const saved = computed(() => props.record.fields[field.value])
const selected = computed(() => saved.value ?? { value: '', source: '', evidence_ids: [], confirmed: false })
const editing = ref<Record<string, boolean>>({})
const correcting = computed(() => !saved.value || editing.value[field.value])
const editor = ref<HTMLElement>()
const heading = ref<HTMLElement>()
const evidencePanel = ref<HTMLElement>()
const previewId = ref('')
const sources: Record<string, string> = { local: '原件抽取', evidence: '原件抽取', model: '模型候选', manual: '人工确认', conflict: '候选值冲突' }
const visibleEvidence = computed(() => field.value ? evidenceForField(props.record, field.value) : [])
const availableIds = computed(() => new Set(visibleEvidence.value.map(item => item.evidence_id)))
const citedEvidence = computed(() => visibleEvidence.value.filter(item => selected.value?.evidence_ids.includes(item.evidence_id)))
const currentEvidence = computed(() => visibleEvidence.value.find(item => item.evidence_id === previewId.value) ?? visibleEvidence.value[0])
const canConfirm = computed(() => !!confirmableFieldEdit(props.record, field.value))
const edit = computed(() => props.edit ?? {
  field_key: field.value,
  value: selected.value?.value ?? '',
  evidence_ids: props.item?.conflict ? [] : citedEvidence.value.map(item => item.evidence_id),
})
const outOfDateEvidence = computed(() => edit.value.evidence_ids.some(id => !availableIds.value.has(id)))
const issueMessages = computed(() => [...new Set(props.item?.issues.filter(issue => !['FIELD_UNVERIFIED', 'FIELD_CONFLICT'].includes(issue.code)).map(issue => issue.message))])

watch(field, () => { previewId.value = '' })
watch(() => props.edit, (value, previous) => {
  if (!value && previous?.field_key === field.value) editing.value[field.value] = false
})
function change(update: Partial<FieldEdit>) {
  emit('edit', { ...edit.value, ...update })
}
function changeValue(value: string) {
  const ids = new Set(visibleEvidence.value.filter(item => item.value === value.trim() && !item.mixed_subjects)
    .map(item => item.evidence_id))
  change({ value, evidence_ids: edit.value.evidence_ids.filter(id => ids.has(id)) })
}
async function startCorrection() {
  editing.value[field.value] = true
  await nextTick()
  editor.value?.querySelector<HTMLElement>('[name="field_value"]')?.focus()
}
async function closeCorrection() {
  editing.value[field.value] = false
  await nextTick()
  heading.value?.focus()
}
function selectEvidence(id: string, checked: boolean) {
  change({ evidence_ids: checked ? [...new Set([...edit.value.evidence_ids.filter(item => availableIds.value.has(item)), id])] :
    edit.value.evidence_ids.filter(item => item !== id) })
}
function adoptEvidence(item: Evidence) {
  if (!item.value || item.mixed_subjects) return
  change({ value: item.value, evidence_ids: [item.evidence_id] })
  editor.value?.querySelector<HTMLElement>('[name="field_value"]')?.focus()
}
async function previewEvidence(id: string) {
  previewId.value = id
  await nextTick()
  evidencePanel.value?.focus()
}
</script>
<template>
  <section class="dd-card">
    <template v-if="item?.field">
      <div class="dd-card-title">
        <h2 ref="heading" tabindex="-1">{{ item.title }}</h2>
        <span class="dd-status">{{ props.edit ? '待保存' : !saved ? '可填写' : selected.confirmed ? '已保存' : item.conflict ? '候选值冲突' : '待核对' }}</span>
      </div>
      <p v-for="message in issueMessages" :key="message" class="muted small">{{ message }}</p>
      <div class="dd-field-inspection">
        <div class="dd-draft-value" aria-label="草稿值">
          <h3>草稿值</h3>
          <p class="dd-text">{{ props.edit?.value || selected.value || '待填写' }}</p>
          <p v-if="sources[selected.source]" class="muted small">{{ selected.source === 'manual' && !selected.evidence_ids.length ? '手工填写' : sources[selected.source] }}</p>
        </div>
        <aside ref="evidencePanel" class="dd-current-evidence" aria-label="当前证据" tabindex="-1">
          <h3>{{ currentEvidence && selected.evidence_ids.includes(currentEvidence.evidence_id) ? '引用证据' : '关联证据' }}</h3>
          <template v-if="currentEvidence">
            <p><strong>{{ currentEvidence.file_name }}</strong></p>
            <p class="muted small">{{ currentEvidence.locator }}</p>
            <p class="dd-text">{{ currentEvidence.text }}</p>
            <div class="dd-actions">
              <button type="button" class="text-button" @click="emit('evidence', currentEvidence)">放大证据</button>
              <button v-if="correcting && currentEvidence.value && !currentEvidence.mixed_subjects" type="button" class="text-button" :disabled="disabled"
                @click="adoptEvidence(currentEvidence)">采用此证据</button>
            </div>
          </template>
          <p v-else class="muted small">当前字段没有可比对的证据。</p>
        </aside>
      </div>
      <ul v-if="visibleEvidence.length > 1 && !correcting" class="dd-evidence-sources" aria-label="查看其他来源">
        <li v-for="item in visibleEvidence" :key="item.evidence_id">
          <button type="button" class="text-button" :aria-pressed="currentEvidence?.evidence_id === item.evidence_id"
            @click="previewId = item.evidence_id">{{ item.file_name }} · {{ item.locator }}</button>
        </li>
      </ul>
      <div v-if="correcting" ref="editor" class="dd-form dd-field-correction">
        <label for="dd-value">{{ saved ? '更正值' : '填写值' }}</label>
        <textarea id="dd-value" name="field_value" :value="edit.value" rows="2" :disabled="disabled"
          maxlength="5000" @input="changeValue(($event.target as HTMLTextAreaElement).value)" />
        <fieldset v-if="visibleEvidence.length || outOfDateEvidence"><legend>引用证据</legend>
          <p v-if="outOfDateEvidence" class="muted small">原选证据已变化，请重新选择。</p>
          <button v-if="outOfDateEvidence" class="text-button" type="button" :disabled="disabled"
            @click="change({ evidence_ids: [] })">改为手工填写</button>
          <div v-for="item in visibleEvidence" :key="item.evidence_id" class="dd-evidence-line">
            <AppCheckbox name="evidence" :disabled="disabled || item.mixed_subjects || item.value !== edit.value.trim()"
              :model-value="edit.evidence_ids.includes(item.evidence_id)"
              @update:model-value="selectEvidence(item.evidence_id, $event === true)">{{ item.file_name }} · {{ item.locator }}</AppCheckbox>
            <button type="button" class="text-button" :aria-label="'查看证据：' + item.file_name + ' · ' + item.locator"
              :aria-pressed="currentEvidence?.evidence_id === item.evidence_id" @click="previewEvidence(item.evidence_id)">查看证据</button>
          </div>
        </fieldset>
        <p v-if="!edit.evidence_ids.length" class="muted small">没有引用证据的值将以「手工填写」写入草稿。</p>
        <div v-if="saved" class="dd-actions dd-field-actions">
          <button class="button" type="button" @click="closeCorrection">收起更正</button>
        </div>
      </div>
      <div v-else class="dd-card-title dd-field-actions">
        <p v-if="canConfirm && !props.edit" class="muted small">引用证据与草稿值一致，可随整案保存。</p>
        <button class="button" type="button" :disabled="disabled" @click="startCorrection">{{ props.edit ? '继续更正' : '更正字段' }}</button>
      </div>
    </template>
  </section>
</template>
