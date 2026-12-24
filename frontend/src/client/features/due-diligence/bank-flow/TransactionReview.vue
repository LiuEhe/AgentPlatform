<script setup lang="ts">
import { computed, onActivated, onDeactivated, reactive, ref, watch } from 'vue'
import AppCheckbox from '../../../../shared/components/AppCheckbox.vue'
import MaterialPreview from '../MaterialPreview.vue'
import CaseDialog from '../CaseDialog.vue'
import { transactionPage } from '../api'
import type { CaseView, Material, SaveReview } from '../types'
import { money, name, states, type Flow, type Transaction, type TransactionPage, type BankPatch } from './types'

const props = defineProps<{ flow: Flow; record: CaseView; save: SaveReview; disabled: boolean; focusId: string; account: string }>()
const emit = defineEmits<{ scope: [] }>()
const filter = reactive({ account_id: props.account, search: props.focusId, start: '', end: '', minimum: '', maximum: '', state: '', direction: '' })
const page = ref(1)
const refresh = ref(0)
const data = ref<TransactionPage>()
const error = ref('')
const busy = ref(false)
const loading = ref(false)
const selected = reactive(new Map<string,Transaction>())
const rows = computed(() => [...selected.values()])
const opt = { include: '纳入经营', exclude: '排除交易', reset: '撤销复核', transfer: '关联互转', refund: '关联退款', unlink: '解除关联' }
const action = ref<keyof typeof opt>()
const reason = ref('')
const category = ref('非经营收支')
const reversed = ref(false)
const saveError = ref('')
const shown = ref<Material>()
const position = ref('')
const accountName = (id: string) => props.flow.accounts.find(a => a.id === id)
const request = ref<Record<string,string>>({})
const eligible = (r: Transaction) => !['outside', 'blocked'].includes(r.review_state)
const active = ref(true)
function search() {
  const entries = Object.entries(filter).map(([k,v]) => [k,v.trim()] as const).filter(([,v]) => v)
  for (const [key,value] of entries) {
    if (['start','end'].includes(key) && !/^\d{4}-\d\d-\d\d$/.test(value)) { error.value = '日期请按 YYYY-MM-DD 填写。'; return }
    if (['minimum','maximum'].includes(key) && !/^\d+(\.\d{1,2})?$/.test(value)) { error.value = '请填写非负金额，最多两位小数。'; return }
  }
  page.value = 1
  request.value = Object.fromEntries(entries)
}
function clear() {
  Object.assign(filter, { account_id: '', search: '', start: '', end: '', minimum: '', maximum: '', state: '', direction: '' })
  search()
}
function toggle(r: Transaction) {
  if (selected.has(r.id)) selected.delete(r.id)
  else if (selected.size < 500) selected.set(r.id, r)
}
const visible = computed(() => data.value?.items.filter(eligible) ?? [])
const all = computed({ get: () => !!visible.value.length && visible.value.every(r => selected.has(r.id)),
  set: value => { for (const r of visible.value) if (selected.has(r.id) !== value) toggle(r) } })
function total(incoming: boolean) {
  let sum = 0n
  for (const r of rows.value) {
    if (r.amount.startsWith('-') === incoming) continue
    const [whole, fraction = ''] = r.amount.replace('-', '').split('.')
    sum += BigInt(whole! + fraction.padEnd(2,'0').slice(0,2))
  }
  return money(String(sum / 100n) + '.' + String(sum % 100n).padStart(2, '0'))
}
const selectedTotals = computed(() => '已选 ' + selected.size + ' 笔 · 收入 ' + total(true) + ' 元 · 支出 ' + total(false) + ' 元')
function confirm(mode: keyof typeof opt) {
  action.value = mode
  saveError.value = ''
  category.value = '非经营收支'
  reason.value = ''
  reversed.value = rows.value[1]?.suggested === '退款冲正'
}
async function submit() {
  if (busy.value || props.disabled || !action.value) return
  const note = reason.value.trim()
  if (!note) { saveError.value = '请填写本次核实依据。'; return }
  const mode = action.value
  let op: BankPatch['review_actions'][0]
  if (mode === 'refund' || mode === 'transfer' || mode === 'unlink') {
    if (selected.size !== 2) return
    op = { op: 'bank_flow.link', kind: mode === 'unlink' ? 'reset' : mode,
      source: rows.value[reversed.value ? 1 : 0]!.id, target: rows.value[reversed.value ? 0 : 1]!.id, reason: note }
  } else {
    op = { op: 'bank_flow.classify', mode, transaction_ids: [...selected.keys()], reason: note,
      ...(mode === 'exclude' ? { category: category.value } : {}) }
  }
  busy.value = true
  try {
    if (await props.save({ review_actions: [op] })) { action.value = undefined; selected.clear() }
    else saveError.value = '未能保存，请核实账户范围、交易关联及案件版本。选择已保留。'
  } finally { busy.value = false }
}
search()
watch(() => props.record.revision, () => { selected.clear(); action.value = undefined; page.value = 1 })
watch([page, request, refresh, () => props.record.revision, active], async (_, __, cleanup) => {
  if (!active.value) return
  const ctrl = new AbortController()
  cleanup(() => ctrl.abort())
  loading.value = true
  data.value = undefined
  error.value = ''
  try {
    const response = await transactionPage(props.record, page.value, request.value, ctrl.signal)
    if (ctrl.signal.aborted) return
    if (props.record.revision !== response.revision) throw new Error('案件已更新，请刷新后查看。')
    data.value = response
    if (page.value > 1 && !response.items.length) page.value = 1
  } catch (e) {
    if (!ctrl.signal.aborted) error.value = e instanceof Error ? e.message : '读取明细失败'
  } finally { if (!ctrl.signal.aborted) loading.value = false }
}, { immediate: true })
onActivated(() => { active.value = true })
onDeactivated(() => { active.value = false; action.value = undefined; shown.value = undefined; selected.clear() })
</script>
<template>
  <div class="dd-card">
    <div class="dd-card-title"><h2>明细复核</h2><button class="text-button" @click="emit('scope')">核实账户范围 →</button></div>
    <div class="dd-actions">
      <button class="option" :aria-pressed="!filter.account_id" @click="filter.account_id = ''; search()">全部账户</button>
      <button v-for="a in flow.accounts" :key="a.id" class="option" :aria-pressed="filter.account_id === a.id" @click="filter.account_id = a.id; search()">{{ name(a) }}</button>
    </div>
    <div class="dd-actions">
      <button class="option" :aria-pressed="!filter.state" @click="filter.state = ''; search()">全部状态</button>
      <button v-for="(label,k) in states" :key="k" class="option" :aria-pressed="filter.state === k" @click="filter.state = k; search()">{{ label }}</button>
      <button v-for="(label,k) in { income: '流入', expense: '流出' }" :key="k" class="option" :aria-pressed="filter.direction === k" @click="filter.direction = filter.direction === k ? '' : k; search()">{{ label }}</button>
    </div>
    <form class="filters" novalidate @submit.prevent="search">
      <label class="dd-picker-label">对手、摘要或流水号<input v-model="filter.search" maxlength="100" placeholder="输入关键词" /></label>
      <label class="dd-picker-label">开始日期<input v-model="filter.start" placeholder="YYYY-MM-DD" /></label>
      <label class="dd-picker-label">结束日期<input v-model="filter.end" placeholder="YYYY-MM-DD" /></label>
      <label class="dd-picker-label">最小金额（元）<input v-model="filter.minimum" inputmode="decimal" /></label>
      <label class="dd-picker-label">最大金额（元）<input v-model="filter.maximum" inputmode="decimal" /></label>
      <div class="dd-actions"><button class="button" type="submit">筛选</button><button class="text-button" type="button" @click="clear">重置</button></div>
    </form>
    <p class="small muted">可跨页勾选，切换筛选条件保留已选项。最多 500 笔。个人经营收支必须经调查人确认。</p>
    <div v-if="selected.size" class="dd-notice dd-stack">
      <div class="dd-card-title"><strong>{{ selectedTotals }}</strong><button class="text-button" @click="selected.clear()">清空选择</button></div>
      <div class="dd-actions">
        <button v-for="(label,k) in opt" v-show="!['transfer','refund','unlink'].includes(k) || selected.size === 2" :key="k"
          class="button" :class="{ 'button-primary': k === 'include' }" :disabled="disabled || busy" @click="confirm(k)">{{ label }}</button>
      </div>
    </div>
    <p v-if="loading" role="status">正在读取交易…</p>
    <p v-else-if="error" class="field-error" role="alert">{{ error }} <button class="text-button" @click="refresh++">重试</button></p>
    <template v-else-if="data">
      <div class="dd-card-title">
        <span>筛选命中 {{ data.total }} 笔</span>
        <div v-if="data.total > data.size" class="dd-actions">
          <button class="button" :disabled="page === 1" @click="page--">上一页</button>
          {{ page }} / {{ Math.ceil(data.total / data.size) }}
          <button class="button" :disabled="page * data.size >= data.total" @click="page++">下一页</button>
        </div>
      </div>
      <div v-if="data.items.length" class="scroll"><table>
        <thead><tr><th><AppCheckbox v-model="all" :disabled="!visible.length">本页</AppCheckbox></th><th>日期与账户</th><th>对手及摘要</th><th>收付 / 余额（元）</th><th>分类与状态</th><th>来源</th></tr></thead>
        <tbody><tr v-for="r in data.items" :key="r.id">
          <td><AppCheckbox :model-value="selected.has(r.id)" :disabled="!eligible(r) || (!selected.has(r.id) && selected.size >= 500)" @update:model-value="toggle(r)"><span class="visually-hidden">选择 {{ r.date }} {{ r.other }} {{ r.amount }}</span></AppCheckbox></td>
          <td>{{ r.date }} {{ r.clock }}<br>{{ accountName(r.account_id)?.owner }} {{ accountName(r.account_id)?.masked }}</td>
          <td>{{ r.other || '对手未知' }} {{ r.other_account }}<br><span class="muted">{{ r.memo }}</span></td>
          <td><b>{{ money(r.amount) }}</b><br>{{ money(r.balance) }}<br><span v-if="r.balance_error">余额断点</span><span v-if="r.effective && r.link_kind === 'refund'">冲减后 {{ money(r.effective) }}</span>
            <p v-if="r.allocated" class="small muted">已分配合同 {{ money(r.allocated) }}</p></td>
          <td>{{ r.category }} · {{ states[r.review_state] }}
            <p class="small muted">{{ r.excluded || r.reason }}</p>
            <p v-if="r.manual" class="small">原建议 {{ r.suggested }}</p>
            <p v-if="r.suggestion" class="small">模型建议 {{ r.suggestion }} · {{ r.basis }}</p>
            <button v-for="id in r.linked_ids" :key="id" class="text-button" @click="clear(); filter.search = id; search()">关联 {{ id.slice(0,8) }} →</button>
          </td>
          <td>{{ r.number }}<br><button class="text-button" @click="position = r.locator; shown = record.materials.find(m => m.id === r.material_id)">{{ r.file_name }} · {{ r.locator }}</button></td>
        </tr></tbody>
      </table></div>
      <p v-else class="muted">没有符合当前筛选条件的交易。</p>
    </template>
    <CaseDialog v-if="shown" title="核对流水原件" wide @close="shown = undefined">
      <p>{{ shown.file_name }} · {{ position }}</p>
      <MaterialPreview :case-id="record.id" :material="shown" :locator="position" />
    </CaseDialog>
    <CaseDialog v-if="action" :title="opt[action]" @close="!busy && (action = undefined)">
      <div class="dd-stack">
        <strong>{{ selectedTotals }}</strong>
        <p>当前筛选命中 {{ data?.total ?? 0 }} 笔。本次只处理下方列出的交易。</p>
        <div class="selection-list">
          <p v-for="(r,i) in rows" :key="r.id">
            <b v-if="action === 'refund'">{{ i === (reversed ? 1 : 0) ? '退款' : '原交易' }} · </b>
            {{ r.date }} · {{ accountName(r.account_id)?.masked }} · {{ r.other }} · {{ money(r.amount) }} 元 · {{ r.memo }}
          </p>
        </div>
        <button v-if="action === 'refund'" class="text-button" @click="reversed = !reversed">交换退款与原交易</button>
        <div v-if="action === 'exclude'" class="dd-actions">
          <button v-for="k in ['非经营收支','个人消费','关联往来','贷款入账','融资还款']" :key="k" class="option" :aria-pressed="category === k" @click="category = k">{{ k }}</button>
        </div>
        <p v-if="action === 'include'">流入作为经营回款，流出作为经营支出。请先剔除互转、贷款和退款。</p>
        <label class="dd-picker-label">核实依据<input v-model="reason" maxlength="180" placeholder="简述核实情况或凭证出处" /></label>
        <p v-if="saveError" role="alert" class="field-error">{{ saveError }}</p>
        <div class="dd-actions">
          <button class="button" :disabled="busy" @click="action = undefined">取消</button>
          <button class="button button-primary" :disabled="disabled || busy" @click="submit">确认{{ opt[action] }}</button>
        </div>
      </div>
    </CaseDialog>
  </div>
</template>
<style scoped>
.filters { display:grid; grid-template-columns: 1.5fr repeat(4,minmax(100px,1fr)) auto; gap:10px; align-items:end; }
.filters label { min-width:0; }
.selection-list { max-height: 32vh; overflow:auto; font-size:14px; }
@media(max-width:1100px) { .filters { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media(max-width:560px) { .filters { grid-template-columns:minmax(0,1fr); } }
</style>
