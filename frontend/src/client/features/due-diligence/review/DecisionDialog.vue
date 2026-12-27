<script setup lang="ts">
import { computed, ref } from 'vue'
import { errorMessage, type SaveReview, type CaseView } from '../types'
import CaseDialog from '../CaseDialog.vue'
import References from './References.vue'
import type { Fact, Check, Op } from './types'
const props = defineProps<{ record: CaseView; item: Fact | Check; save: SaveReview; disabled: boolean }>()
const emit = defineEmits<{ close: [] }>()
const fact = 'options' in props.item ? props.item : undefined
const check = 'code' in props.item ? props.item : undefined
const selected = ref(fact?.selected || (fact?.options.length===1 ? fact.options[0]?.id : undefined))
const reason = ref('')
const value = ref('')
const aligned = ref(false)
const saving = ref(false)
const error = ref('')
const opinion = ref<HTMLTextAreaElement>()
const choices = computed(() => {
  if (!fact) return { 'validation.confirm':'确认采用', 'validation.request_material':'要求补件', 'validation.not_applicable':'不适用' }
  if (fact.group==='judicial') return { 'basic.review_judicial':'核实查询依据' }
  if (fact.key==='实际控制人') return { 'basic.bind_role':'核实控制关系' }
  if (['company','application'].includes(fact.group) && fact.key && !['法人代表','统一社会信用代码','申请人名称'].includes(fact.key))
    return { 'basic.confirm_field':'采用原值', 'basic.correct_field':'更正识别' }
  return { 'basic.confirm_field':'采用原值' }
})
const op = ref(Object.keys(choices.value)[0] as Op)
async function submit(reset=false) {
  if (saving.value || props.disabled) return
  if (!reset && fact && !selected.value) { error.value='请选择一项原文依据。'; return }
  if (!reset && op.value==='basic.correct_field' && !value.value.trim()) { error.value='请填写原文中的更正值。'; return }
  if (!reset && !reason.value.trim()) { error.value='请填写核实意见或补件原因。'; opinion.value?.focus(); return }
  saving.value=true
  error.value=''
  try {
    const ok = await props.save({ review_actions: [{
      op: reset ? (fact ? 'basic.reset' : 'validation.reopen') : op.value, id: props.item.id, version: props.item.version,
      evidence_id: selected.value, reason: reason.value.trim(),
      value: op.value==='basic.correct_field' ? value.value.trim() : undefined,
      aligned: op.value==='validation.confirm' && aligned.value,
    }] })
    if (ok) emit('close')
    else error.value='保存失败，请核对原件及案件修订后重试。'
  } catch (e) { error.value=errorMessage(e) } finally { saving.value=false }
}
</script>
<template>
  <CaseDialog :title="fact?.label ?? check?.title ?? '复核'" @close="!saving && emit('close')">
    <div class="dd-stack">
      <p v-if="check">{{ check.status }} · {{ check.advice }}</p>
      <p v-if="item.reason" class="dd-notice">上次意见　{{ item.reason }}</p>
      <div v-if="fact" class="dd-stack">
        <button v-for="o in fact.options" :key="o.id" class="dd-card option" :aria-pressed="selected===o.id" @click="selected=o.id">
          <strong>{{ o.value }}</strong><br />{{ o.file }} · {{ o.locator }}
        </button>
        <details><summary>查看原文依据</summary><References :record="record" :target="fact.id" /></details>
      </div>
      <div class="dd-row">
        <button v-for="(label,k) in choices" :key="k" class="button" :aria-pressed="op===k" @click="op=k as Op">{{ label }}</button>
      </div>
      <label v-if="op==='basic.correct_field'">更正值<input v-model="value" maxlength="500" placeholder="须能在原文中定位" /></label>
      <label v-if="check?.alignable && op==='validation.confirm'"><input v-model="aligned" type="checkbox" /> 已核实年度、主体和不含税销售范围一致，可计算差额</label>
      <label>复核意见<textarea ref="opinion" v-model="reason" rows="4" maxlength="500" :aria-invalid="!!error" placeholder="说明选用依据、口径限制或待补材料" /></label>
      <p v-if="error" role="alert" class="field-error">{{ error }}</p>
      <div class="dd-actions">
        <button v-if="item.review!=='未复核'" class="text-button" :disabled="saving || disabled" @click="submit(true)">{{ fact?'恢复自动值':'重开事项' }}</button>
        <button class="button" :disabled="saving" @click="emit('close')">取消</button>
        <button class="button button-primary" :disabled="saving || disabled" @click="submit()">保存复核</button>
      </div>
    </div>
  </CaseDialog>
</template>
<style scoped>
.option { text-align:left; overflow-wrap:anywhere; }
[aria-pressed=true] { color:var(--accent-ink); border-color:var(--accent); background:var(--selection); }
textarea,input:not([type=checkbox]) { margin-top:6px; width:100%; padding:10px; background:var(--surface); color:inherit; border:1px solid var(--border); border-radius:8px; }
</style>
