<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import type { CaseView, SaveReview } from '../types'
import CaseDialog from '../CaseDialog.vue'
import { money } from '../bank-flow/types'
import BusinessList from './BusinessList.vue'
import type { Source, Contract } from './types'

const props = defineProps<{ record: CaseView; source: Source; save: SaveReview; disabled: boolean }>()
const emit = defineEmits<{ close: [] }>()
const parts = reactive(props.source.allocations.map(a => ({ ...a })))
const reason = ref('')
const error = ref('')
const busy = ref(false)
function cents(v: string) {
  if (!/^(?:0|[1-9]\d{0,18})(?:\.\d{1,2})?$/.test(v)) return 0n
  const [whole, frac = ''] = v.split('.')
  return BigInt(whole! + frac.padEnd(2,'0'))
}
function format(v: bigint) {
  return money(String(v / 100n) + '.' + String(v % 100n).padStart(2, '0'))
}
const left = computed(() => cents(props.source.available) - parts.reduce((sum, p) => sum + cents(p.amount_yuan),0n))
const revoked = computed(() => props.source.allocations.filter(a => !parts.some(p => p.contract_id === a.contract_id)))
function append(c: Contract) {
  parts.push({ contract_id: c.id, number: c.number, amount_yuan: '' })
  error.value = ''
}
async function submit() {
  if (busy.value || props.disabled) return
  if (parts.some(p => !cents(p.amount_yuan))) { error.value = '每笔分配须大于零，最多两位小数。'; return }
  if (left.value < 0n) { error.value = '分配超额，请核实各合同金额。'; return }
  if (!reason.value.trim()) { error.value = '请填写分配或撤销依据。'; return }
  busy.value = true
  try {
    const s = props.source
    const ok = await props.save({ review_actions: [{
      op: 'business.allocate', source_kind: s.source_kind, source_id: s.id, source_version: s.version, reason: reason.value.trim(),
      allocations: parts.map(p => ({ contract_id: p.contract_id, amount_yuan: p.amount_yuan })),
    }] })
    if (ok) emit('close')
    else error.value = '未能保存，已保留输入。请核对案件修订及来源状态。'
  } finally { busy.value = false }
}
</script>
<template>
  <CaseDialog title="核实分配" wide @close="!busy && emit('close')">
    <div class="dd-stack">
      <strong>{{ source.other || '对手待核实' }} · {{ source.date }} · {{ source.number }}</strong>
      <p>{{ source.source_kind === 'invoice' ? '发票' : '流水' }}可分配总额 {{ money(source.available) }} 元 · {{ source.basis }}。本次保存将替换该笔的全部分配。</p>
      <div class="dd-notice dd-stack">
        <div class="dd-card-title">
          <strong>分给 {{ parts.length }} 份合同</strong>
          <strong v-if="left < 0n" class="field-error">超出 {{ format(-left) }} 元</strong>
          <strong v-else>剩余 {{ format(left) }} 元</strong>
        </div>
        <div v-for="(p,i) in parts" :key="p.contract_id" class="dd-actions">
          <label class="dd-picker-label">{{ p.number }}（元）
            <input v-model.trim="p.amount_yuan" :aria-label="p.number + ' 分配金额'" inputmode="decimal" maxlength="22" :disabled="busy" />
          </label>
          <button class="text-button" :disabled="busy" @click="parts.splice(i,1)">移除</button>
        </div>
        <p v-if="revoked.length" class="field-error">将撤销 {{ revoked.map(p => p.number + ' ' + money(p.amount_yuan) + ' 元').join('、') }}</p>
        <label class="dd-picker-label">核实依据<input v-model="reason" maxlength="180" :disabled="busy" placeholder="填写结算清单、授权关系或撤销依据" /></label>
        <p v-if="error" role="alert" class="field-error">{{ error }}</p>
        <div class="dd-actions">
          <button class="button" :disabled="busy" @click="emit('close')">取消</button>
          <button class="button button-primary" :disabled="busy || disabled" @click="submit">{{ parts.length ? '确认分配' : '确认不分配' }}</button>
        </div>
      </div>
      <strong>选择同方向合同</strong>
      <BusinessList v-slot="{ rows }" kind="contracts" :record="record" :source="source.id" :size="6">
        <div v-for="c in rows" :key="c.id" class="dd-card-title">
          <div>{{ c.number }} · {{ c.other }} · {{ money(c.total) }} 元
            <p class="small muted">{{ source.candidates.includes(c.id) ? '同一对手' : '对手不同，请核实代收代付授权' }} · {{ c.product }} · {{ c.basis }}</p>
          </div>
          <button class="button" :disabled="busy || parts.some(p => p.contract_id === c.id)" @click="append(c)">添加 {{ c.number }}</button>
        </div>
      </BusinessList>
    </div>
  </CaseDialog>
</template>
