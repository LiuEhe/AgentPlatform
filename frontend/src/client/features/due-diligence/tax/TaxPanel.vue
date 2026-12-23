<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ReviewTabs from '../ReviewTabs.vue'
import { taxPage } from '../api'
import type { CaseView, SaveReview } from '../types'
import TaxDetails from './TaxDetails.vue'
import { money, type TaxSummary, type TaxPage, type Selection } from './types'

const props = defineProps<{ record: CaseView; saved: TaxSummary; disabled: boolean; save: SaveReview }>()
defineEmits<{ materials: [] }>()
const tabs = ['纳税概览', '增值税', '企业所得税', '完税记录', '财税核验']
const tab = ref('纳税概览')
const filter = ref<Selection>({ ...props.saved.selection })
const page = ref(1)
const result = ref<TaxPage>()
const error = ref('')
const refreshing = ref(false)
const confirming = ref(false)
const saving = ref(false)
const retry = ref(0)
const changed = computed(() => props.saved.invalid_scope || JSON.stringify(filter.value) !== JSON.stringify(props.saved.selection))
const tax = computed(() => result.value?.summary ?? props.saved)
const manual = computed(() => '上年纳税额' in props.record.draft.manual)
const hasScope = computed(() => filter.value.subject_ids.length > 0)
const subject = (id: string) => props.saved.subjects.find(s => s.id === id)?.name
function toggle(key: 'subject_ids' | 'tax_kinds', value: string) {
  const current = filter.value[key]
  filter.value[key] = current.includes(value) ? current.filter(v => v !== value) : [...current, value].sort()
}
watch([filter, tab], () => { page.value = 1 }, { deep: true, flush: 'sync' })
watch([filter, tab, page, retry], async (_, __, cleanup) => {
  confirming.value = false
  error.value = ''
  result.value = undefined
  refreshing.value = false
  if (!hasScope.value || (!changed.value && tab.value === '纳税概览')) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  refreshing.value = true
  try {
    const kind = ['overview', 'vat', 'cit', 'payments', 'checks'][tabs.indexOf(tab.value)]!
    const data = await taxPage(props.record, kind, page.value, changed.value ? filter.value : null, controller.signal)
    if (controller.signal.aborted) return
    if (data.revision !== props.record.revision) throw new Error('案件已更新，请刷新后查看。')
    result.value = data
  } catch (e) {
    if (!controller.signal.aborted) error.value = e instanceof Error ? e.message : '读取税务资料失败'
  } finally {
    if (!controller.signal.aborted) refreshing.value = false
  }
}, { deep: true, immediate: true })
async function adopt() {
  if (saving.value || props.disabled || refreshing.value || error.value) return
  const t = tax.value
  if (t.missing.length && !confirming.value) { confirming.value = true; return }
  saving.value = true
  try {
    await props.save({ review_actions: [{ op: t.missing.length ? 'tax.confirm_partial' : 'tax.select',
      field: '上年纳税额', version: t.version, selection: t.selection }] })
  } finally { saving.value = false }
}
</script>
<template>
  <section class="dd-stack tax" aria-label="税务分析">
    <ReviewTabs v-model="tab" secondary label="税务分析内容" :items="tabs" />
    <div v-if="!saved.subjects.length" class="dd-card">
      <h2>暂无可核实的纳税主体</h2>
      <p>请添加增值税、企业所得税申报表或完税证明并完成识别。申报表中的已缴金额仅用于对照。</p>
      <p v-for="warning in saved.warnings" :key="warning">{{ warning }}</p>
      <button class="button" @click="$emit('materials')">返回材料识别</button>
    </div>
    <template v-else>
      <div class="filters">
        <div class="dd-actions">
          <span class="muted">纳税主体</span>
          <template v-for="s in saved.subjects" :key="s.id">
            <span v-if="saved.subjects.length === 1 && saved.applicant === s.id && filter.subject_ids.includes(s.id)">{{ s.name }} · {{ s.tax_id || '税号待核实' }}</span>
            <button v-else :aria-pressed="filter.subject_ids.includes(s.id)" class="chip" @click="toggle('subject_ids', s.id)">
              {{ s.name }} · {{ s.tax_id || '税号待核实' }}{{ s.id === saved.applicant ? '（申请人）' : '' }}</button>
          </template>
        </div>
        <template v-if="tab === '纳税概览' || tab === '完税记录'">
          <div class="dd-actions">
            <span class="muted">统计年度</span>
            <button v-for="year in saved.years" :key="year" class="chip" :aria-pressed="year === filter.year" @click="filter.year = year">{{ year }} 年</button>
            <span class="muted">日期口径</span>
            <button class="chip" :aria-pressed="filter.date_basis === 'treasury'" @click="filter.date_basis = 'treasury'">实际入退库日</button>
            <button class="chip" :aria-pressed="filter.date_basis === 'period'" @click="filter.date_basis = 'period'">税款所属期</button>
            <span class="muted">采用金额</span>
            <button class="chip" :aria-pressed="filter.amount_basis === 'net'" @click="filter.amount_basis = 'net'">实缴净额</button>
            <button class="chip" :aria-pressed="filter.amount_basis === 'gross'" @click="filter.amount_basis = 'gross'">实缴总额</button>
          </div>
          <div v-if="saved.kinds.length" class="dd-actions">
            <span class="muted">税费选择</span>
            <button v-for="kind in saved.kinds" :key="kind" class="chip" :aria-pressed="filter.tax_kinds.includes(kind)" @click="toggle('tax_kinds', kind)">
              {{ filter.tax_kinds.includes(kind) ? '✓ ' : '' }}{{ kind }}</button>
          </div>
        </template>
        <p v-if="saved.invalid_scope" class="dd-notice">原采用范围已失效，请核对当前可用主体和税种后重新采用。</p>
        <button v-else-if="changed" class="text-button" @click="filter = { ...saved.selection }">还原已保存范围</button>
      </div>
      <p v-if="!hasScope" class="dd-notice">请先核对纳税主体，再选择要查看的企业。</p>
      <p v-else-if="refreshing" role="status">正在核对所选范围…</p>
      <div v-else-if="error" role="alert" class="dd-notice">{{ error }} <button class="text-button" @click="retry++">重试</button></div>
      <template v-else-if="tab === '纳税概览'">
        <p v-if="changed" class="small muted">报告当前使用 {{ record.draft.values['上年纳税额'] || '空白' }} · {{ saved.selected_names.join('、') || '主体待选' }} · {{ saved.selection.year }} 年 · {{ saved.label }}</p>
        <div class="figures">
          <div v-for="(label, k) in { gross: '实缴总额', refund: '退税额', net: '实缴净额' }" :key="k" :class="{ picked: filter.amount_basis === k }">
            <span class="small muted">{{ label }}（元）</span><strong>{{ money(tax.amount === null ? null : tax[k]) }}</strong>
          </div>
        </div>
        <div class="dd-card">
          <div class="dd-card-title">
            <h2>上年纳税额 · {{ changed ? '预览，尚未保存' : manual ? '人工填写' : saved.adopted ? '报告已采用' : '待核实' }}</h2>
            <button v-if="tax.amount !== null && (changed || !saved.adopted) && !confirming"
              class="button button-primary" :disabled="disabled || saving" @click="adopt">{{ tax.missing.length ? '复核并用于报告' : '用于报告' }}</button>
          </div>
          <p class="small">{{ tax.selected_names.join('、') }} · {{ filter.year }} 年 · {{ tax.label }} · {{ money(tax.amount) }} 元</p>
          <p v-if="manual" class="dd-notice">报告保留人工值 {{ record.draft.manual['上年纳税额'] || '（留空）' }}。如需自动填入，请在报告草稿恢复自动值。</p>
          <div v-if="tax.missing.length" class="dd-notice">
            <b>{{ tax.confirmed ? '已按现有资料确认' : '请核实资料覆盖范围' }}</b>
            <p v-for="message in tax.missing" :key="message">{{ message }}</p>
            <p>缺少缴退税记录不代表未缴税。确认后仅按现有凭证填写，并披露覆盖范围。</p>
          </div>
          <div v-if="confirming" class="dd-actions" role="group" aria-label="确认采用范围">
            <button class="button" @click="confirming = false">取消</button>
            <button class="button button-primary" :disabled="disabled || saving" @click="adopt">已核对主体及缺项，确认采用 {{ money(tax.amount) }} 元</button>
          </div>
          <p v-if="tax.text">税务评价 · {{ tax.text }}</p>
          <p v-else-if="tax.model_error || tax.stale || (tax.amount !== null && !changed)" class="muted small">税务评价{{ tax.stale ? '待复核' : '尚未生成' }}，可点击「更新 AI 分析」。</p>
        </div>
        <div v-if="tax.by_kind.length" class="dd-card">
          <div class="dd-card-title"><h2>缴退税汇总（元）</h2><button class="text-button" @click="tab = '完税记录'">核对完税记录 →</button></div>
          <div class="table-wrap"><table>
            <thead><tr><th>税种</th><th>实缴总额</th><th>退税额</th><th>实缴净额</th></tr></thead>
            <tbody><tr v-for="row in tax.by_kind" :key="row.kind"><td>{{ row.kind }}</td><td>{{ money(row.gross) }}</td><td>{{ money(row.refund) }}</td><td>{{ money(row.net) }}</td></tr></tbody>
            <tfoot v-if="filter.subject_ids.length > 1"><tr v-for="row in tax.by_subject" :key="row.id"><td>{{ subject(row.id) }}</td><td>{{ money(row.gross) }}</td><td>{{ money(row.refund) }}</td><td>{{ money(row.net) }}</td></tr></tfoot>
          </table></div>
        </div>
      </template>
      <TaxDetails v-else-if="result" v-model="page" :tab="tab" :result="result" />
    </template>
  </section>
</template>
<style scoped>
.tax { grid-template-columns: minmax(0,1fr); line-height: 1.65; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.filters { display: grid; gap: 10px; font-size: 14px; justify-items: start; }
.chip { padding: 5px 12px; border: 1px solid var(--border); background: var(--surface); border-radius: 6px; }
.chip[aria-pressed=true], .figures .picked { border-color: var(--accent); color: var(--accent-ink); }
.figures { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 12px; }
.figures div { padding: 16px; background: var(--surface); border: 1px solid var(--border); border-radius: 9px; }
.figures strong { display: block; margin-top: 6px; font-size: clamp(16px,1.55vw,23px); }
.tax :deep(.table-wrap) { overflow: auto; max-height: 58vh; }
.tax :deep(table) { width: 100%; border-collapse: collapse; font-size: 14px; }
.tax :deep(:is(th,td)) { min-width: 100px; padding: 9px; text-align: right; border-bottom: 1px solid var(--border); }
.tax :deep(th) { background: var(--sidebar); position: sticky; top: 0; }
.tax :deep(:is(th,td):first-child) { text-align: left; }
.tax :deep(summary) { cursor: pointer; color: var(--accent-ink); }
@media (max-width: 650px) {
  .figures { grid-template-columns: 1fr; gap: 6px; }
  .figures div { display: flex; justify-content: space-between; flex-wrap: wrap; align-items: center; padding: 8px 12px; }
}
</style>
