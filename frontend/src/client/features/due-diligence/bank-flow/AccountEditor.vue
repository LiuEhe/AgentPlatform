<script setup lang="ts">
import { computed, ref, reactive } from 'vue'
import AppCheckbox from '../../../../shared/components/AppCheckbox.vue'
import CaseDialog from '../CaseDialog.vue'
import type { SaveReview } from '../types'
import { name, type Flow } from './types'
const props = defineProps<{ flow: Flow; save: SaveReview; disabled: boolean }>()
const emit = defineEmits<{ close: [] }>()
const ids = ref(props.flow.accounts.filter(a => a.selected).map(a => a.id))
const own = ref(props.flow.accounts.filter(a => a.own).map(a => a.id))
const basis = ref(props.flow.flow_basis)
const personal = reactive(Object.fromEntries(props.flow.accounts.map(a => [a.id, a.relationship])))
const individuals = computed(() => props.flow.accounts.filter(a => ids.value.includes(a.id) && a.role === 'personal'))
const busy = ref(false)
const error = ref('')
async function apply() {
  if (busy.value || props.disabled) return
  if (individuals.value.some(a => !personal[a.id]?.trim())) { error.value = '请填写个人账户与企业的经营关系及授权依据。'; return }
  if (individuals.value.length && basis.value && basis.value !== 'receipts') { error.value = '包含个人账户时仅可选择经营净回款，避免计入非经营交易。'; return }
  busy.value = true
  try {
    const ok = await props.save({ review_actions: [{ op: 'bank_flow.select_accounts', account_ids: ids.value,
      own_ids: own.value.filter(id => ids.value.includes(id)), flow_basis: basis.value,
      personal: Object.fromEntries(individuals.value.map(a => [a.id, personal[a.id]!.trim()])) }] })
    if (ok) emit('close')
    else error.value = '未能保存，选择已保留。请核对当前案件修订。'
  } finally { busy.value = false }
}
</script>
<template>
  <CaseDialog title="核实账户与报告范围" @close="!busy && emit('close')">
    <div class="dd-stack">
      <p>选择个人账户前请核实用途和授权。经营交易仍需逐笔或批量确认。</p>
      <div v-for="a in flow.accounts" :key="a.id" class="dd-notice">
        <AppCheckbox v-model="ids" :value="a.id" :disabled="busy || a.role === 'unverified'">{{ name(a) }}</AppCheckbox>
        <p class="small muted">{{ a.sources.join('、') }}</p>
        <p v-if="a.role === 'unverified'">请补充可核实户名和完整账号的原件。</p>
        <template v-if="ids.includes(a.id)">
          <label v-if="a.role === 'personal'" class="dd-picker-label">经营关系与授权依据
            <input v-model="personal[a.id]" maxlength="180" placeholder="填写实际核实依据，无需填写完整账号" /></label>
          <AppCheckbox v-model="own" :value="a.id">已确认是我行账户</AppCheckbox>
        </template>
      </div>
      <strong>销售收入核实 · 近 6 个完整月的流量口径</strong>
      <div class="dd-actions">
        <button v-for="(label, k) in { blank: '留空', receipts: '经营净回款', inflow: '原始流入', both: '双边收付' }" :key="k"
          class="option" :aria-pressed="(basis ?? 'blank') === k" @click="basis = k === 'blank' ? null : k">{{ label }}</button>
      </div>
      <p class="small">移出账户或变更个人授权依据后，相关交易确认和关联需重新核实。已填写的报告内容会保留。</p>
      <p v-if="error" class="field-error" role="alert">{{ error }}</p>
      <div class="dd-actions">
        <button class="button" :disabled="busy" @click="emit('close')">取消</button>
        <button class="button button-primary" :disabled="busy || disabled" @click="apply">确认采用 {{ ids.length }} 个账户</button>
      </div>
    </div>
  </CaseDialog>
</template>
