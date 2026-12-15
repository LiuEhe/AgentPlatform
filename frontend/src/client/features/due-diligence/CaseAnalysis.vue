<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowRight, ChevronLeft, ChevronRight } from '@lucide/vue'
import { details } from './api'
import CaseDialog from './CaseDialog.vue'
import { errorMessage, type Analysis, type AnalysisEdit, type CaseView, type Detail, type DetailKind, type Metric } from './types'

const props = defineProps<{ record: CaseView; data: Analysis; disabled: boolean }>()
const emit = defineEmits<{ edit: [value: AnalysisEdit]; preview: [id: string]; review: []; materials: []; refresh: [] }>()
const selected = ref<Metric>()
const kind = ref<DetailKind>()
const page = ref(0)
const rows = ref<Detail[]>([])
const more = ref(false)
const error = ref('')
const loading = ref(false)
const notes = ref<Record<string, string>>({})
const states = ref<Record<string, string>>({})
const statuses = ['待核实', '已说明', '已补件', '已解决']
const categories = ['经营回款', '经营支出', '内部互转', '贷款入账', '退款冲正', '关联往来', '待分类']
const format = (value: string) => {
  const [integer = '', fraction] = value.split('.')
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? '.' + fraction : '')
}
const names = ['营业收入', '销项开票不含税金额', '经营回款金额', '资产负债率']
const periods = computed(() => [...new Set(props.data.metrics.filter(m => names.includes(m.label)).map(m => m.period))].sort().reverse())
const period = ref('')
const showing = computed(() => period.value || periods.value.find(p => p.length === 4) || periods.value[0])
const cards = computed(() => names.map(name => props.data.metrics.find(m => m.label === name && m.period === showing.value)))
const max = computed(() => Math.max(1, ...cards.value.slice(0, 3).map(m => Math.abs(Number(m?.value) || 0))))
const evidence = computed(() => new Map(props.record.evidence.map(e => [e.evidence_id, e])))
const source = (ids: string[]) => ids.map(id => evidence.value.get(id)).filter(e => !!e)
function showRows(value: DetailKind) {
  kind.value = value
  page.value = 0
}
watch(() => props.data.fingerprint, () => {
  selected.value = undefined
  notes.value = {}
  states.value = {}
  period.value = ''
})
watch([kind, page, () => props.record.revision], async ([type, index, revision], _, onCleanup) => {
  rows.value = []
  error.value = ''
  more.value = false
  if (!type) return
  const request = new AbortController()
  onCleanup(() => request.abort())
  loading.value = true
  try {
    const result = await details(props.record, type, index * 50, request.signal)
    if (!request.signal.aborted && result.revision === revision) {
      rows.value = result.items
      more.value = result.more
    }
  } catch (reason) {
    if (!request.signal.aborted) error.value = errorMessage(reason)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
})
</script>

<template>
  <div class="dd-stack dd-analysis">
    <div class="dd-card-title">
      <div><h2>企业分析</h2><p class="small muted">按本案已提供的材料复算，点击指标查看依据。未核实数据仅供调查。</p></div>
      <div class="dd-actions">
        <button class="button" @click="emit('materials')">补充材料</button>
        <button class="button" :disabled="disabled" @click="emit('refresh')">重新分析</button>
        <button class="button button-primary" @click="emit('review')">调查复核 <ArrowRight :size="16" /></button>
      </div>
    </div>
    <div v-if="record.issues.some(issue => issue.blocking)" class="dd-notice">
      尚有 {{ record.issues.filter(issue => issue.blocking).length }} 项出报条件待核实。缺失、未读全或主体不符的材料无法支持完整统计。
      <button type="button" class="text-button" @click="emit('review')">查看核验清单</button>
    </div>
    <p v-if="data.model_error" class="dd-notice" role="status">模型未完成分析，已保留代码复算结果。可重新分析。</p>
    <section class="dd-card">
      <div class="dd-card-title"><h2>收入与偿债能力</h2>
        <div class="dd-actions periods"><button v-for="p in periods" :key="p" class="text-button" :aria-pressed="p === showing" @click="period = p">{{ p }}</button></div>
      </div>
      <div class="metrics">
        <button v-for="(m, i) in cards" :key="names[i]" :disabled="!m" @click="selected = m">
          <span>{{ names[i] }}</span>
          <strong>{{ m?.value != null ? format(m.value) + m.unit : '资料不足' }}</strong>
          <span v-if="i < 3" class="track"><i :style="{ width: Math.abs(Number(m?.value ?? 0)) / max * 100 + '%' }"></i></span>
        </button>
      </div>
      <p class="small muted">销项开票与回款仅统计所提供明细，不同税额和结算口径需分别核实。</p>
    </section>
    <div class="panels">
      <div class="dd-stack">
        <section class="dd-card">
          <h2>财务与经营指标</h2>
          <p v-if="!data.metrics.length" class="muted">请补充带期间、单位的财务报表或流水及开票明细。</p>
          <template v-for="p in [...new Set(data.metrics.map(m => m.period))]" :key="p">
            <details :open="p === showing">
              <summary>{{ p }} · 计算明细</summary>
              <button v-for="m in data.metrics.filter(row => row.period === p)" :key="m.id" class="metric" @click="selected = m">
                <span>{{ m.label }}</span><strong>{{ m.value == null ? '无法计算' : format(m.value) + m.unit }}</strong><ChevronRight :size="14" />
              </button>
            </details>
          </template>
        </section>
        <section class="dd-card">
          <h2>交易与发票</h2>
          <div class="dd-actions">
            <button class="button" :disabled="!data.counts.transactions" @click="showRows('transactions')">银行流水 {{ data.counts.transactions }}</button>
            <button class="button" :disabled="!data.counts.invoices" @click="showRows('invoices')">发票明细 {{ data.counts.invoices }}</button>
          </div>
          <details v-if="data.monthly.length"><summary>账户月度收支（元）</summary>
            <p v-for="m in data.monthly" :key="m.account + m.period" class="dd-row small">{{ m.period }} · {{ m.account }}<br>流入 {{ m.income }}　流出 {{ m.expense }}　末笔余额 {{ m.balance || '未提供' }}</p>
          </details>
          <details v-if="data.parties.length"><summary>主要交易对手</summary>
            <p v-for="p in data.parties" :key="p.period + p.other + p.label" class="dd-row small">{{ p.period }} · {{ p.other }}<br>{{ p.label }} {{ p.amount }} 元　{{ p.share ? '占同类 ' + p.share + '%' : '' }}</p>
          </details>
        </section>
      </div>
      <section class="dd-card">
        <h2>调查清单 · {{ data.questions.length }}</h2>
        <p v-if="!data.questions.length" class="muted">暂无可定位的疑点，请继续核对材料覆盖范围。</p>
        <details v-for="(q, index) in data.questions" :key="q.key" :open="index === 0">
          <summary>{{ q.title }} · {{ q.status }}</summary>
          <button v-if="q.material_id" class="text-button" @click="emit('preview', q.material_id)">对照图像原件</button>
          <p>{{ q.reason }}</p><p class="muted">{{ q.action }}</p>
          <button v-for="e in source(q.evidence_ids).slice(0, 6)" :key="e.evidence_id" class="text-button" @click="emit('preview', e.material_id)">{{ e.file_name }} · {{ e.locator }}</button>
          <div class="dd-actions"><button v-for="s in statuses" :key="s" class="button" :aria-pressed="(states[q.key] ?? q.status) === s" @click="states[q.key] = s">{{ s }}</button></div>
          <textarea :value="notes[q.key] ?? q.text" :aria-label="q.title + '调查说明'" placeholder="填写核实经过和处理依据" maxlength="3000" rows="3" @input="notes[q.key] = ($event.target as HTMLTextAreaElement).value"></textarea>
          <button class="button" :disabled="disabled || ((states[q.key] ?? q.status) !== '待核实' && !(notes[q.key] ?? q.text).trim())"
            @click="emit('edit', { kind: 'question', key: q.key, status: states[q.key] ?? q.status, text: notes[q.key] ?? q.text })">保存调查说明</button>
        </details>
      </section>
    </div>
    <section class="dd-card">
      <h2>分析草稿</h2>
      <p class="small muted">基础数据来自证据与公式。请编辑文字说明，核对原件后逐章确认。依据发生变化后需重新确认。</p>
      <details v-for="ch in data.chapters" :key="ch.key">
        <summary>{{ ch.key }} · {{ ch.confirmed ? '已确认' : '待核实' }}</summary>
        <p>{{ ch.base }}</p>
        <button v-for="e in source(ch.evidence_ids).slice(0, 6)" :key="e.evidence_id" class="text-button" @click="emit('preview', e.material_id)">{{ e.file_name }} · {{ e.locator }}</button>
        <textarea :value="notes[ch.key] ?? ch.text" :aria-label="ch.key + '说明'" maxlength="3000" rows="3" placeholder="补充分析说明，数值请在原始字段中核验" @input="notes[ch.key] = ($event.target as HTMLTextAreaElement).value"></textarea>
        <div class="dd-actions">
          <button v-for="confirm in [false, true]" :key="String(confirm)" class="button" :disabled="disabled" @click="emit('edit', { kind: 'chapter', key: ch.key, text: notes[ch.key] ?? ch.text, confirmed: confirm })">{{ confirm ? '确认章节' : '保存为草稿' }}</button>
        </div>
      </details>
    </section>
    <CaseDialog v-if="selected" :title="selected.label" @close="selected = undefined">
      <p>{{ selected.period }} · {{ selected.formula }}</p>
      <strong>{{ selected.value == null ? selected.reason : selected.value + selected.unit }}</strong>
      <p v-for="x in selected.inputs" :key="x.label + x.period">{{ x.period }} · {{ x.label }}　{{ x.value }}{{ x.unit }}</p>
      <button v-for="e in source(selected.evidence_ids)" :key="e.evidence_id" class="text-button" @click="emit('preview', e.material_id)">{{ e.file_name }} · {{ e.locator }} · {{ e.text }}</button>
      <p v-if="source(selected.evidence_ids).length < selected.evidence_ids.length">逐笔数据可从交易与发票的明细查看。</p>
    </CaseDialog>
    <CaseDialog v-if="kind" wide :title="kind === 'transactions' ? '银行流水' : '发票明细'" @close="kind = undefined">
      <p v-if="error" class="field-error" role="alert">{{ error }}</p>
      <p v-if="loading" role="status">正在读取明细…</p>
      <article v-for="r in rows" :key="r.id" class="dd-row">
        <strong>{{ r.date }} · {{ r.other || '对手未知' }}　{{ r.amount }} 元 · {{ r.category }}</strong>
        <p>{{ r.number }} {{ r.account }} {{ r.memo }} {{ r.tax ? '税额 ' + r.tax : '' }} {{ r.excluded }}</p>
        <button class="text-button" @click="emit('preview', r.material_id)">{{ r.file_name }} · {{ r.locator }}</button>
        <p v-if="r.suggestion" class="small muted">模型建议 {{ r.suggestion }} · {{ r.basis }}</p>
        <div v-if="kind === 'transactions' && !r.excluded" class="dd-actions">
          <button v-for="category in categories" :key="category" class="button" :disabled="disabled" :aria-pressed="category === r.category"
            @click="emit('edit', { kind: 'transaction', key: r.id, text: category })">{{ category }}</button>
        </div>
      </article>
      <div class="dd-actions"><button class="button" :disabled="loading || !page" @click="page--"><ChevronLeft :size="14" />上一页</button>第 {{ page + 1 }} 页<button class="button" :disabled="loading || !more" @click="page++">下一页<ChevronRight :size="14" /></button></div>
    </CaseDialog>
  </div>
</template>

<style scoped>
.dd-analysis, .panels > * { min-width: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.dd-analysis h2 { margin: 0; font-size: 17px; }
.panels, .metrics { display: grid; grid-template-columns: 1.15fr 1fr; gap: 16px; align-items: start; }
.metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.metrics button { display: grid; gap: 10px; text-align: left; color: var(--muted); padding: 12px; border-radius: 8px; }
.metrics button:hover, .metric:hover { background: var(--accent-soft); }
.metrics strong { font-size: clamp(16px, 1.5vw, 24px); color: var(--ink); }
.track { width: 100%; height: 5px; background: var(--border); border-radius: 5px; }
.track i { display:block; height:100%; background: var(--accent); border-radius: inherit; }
details { border-top: 1px solid var(--border); padding: 12px 0; }
summary { cursor:pointer; font-weight: 550; }
details[open] summary { color: var(--accent-ink); margin-bottom: 10px; }
details > * + * { margin-top: 10px; }
.metric { display:grid; grid-template-columns: 1fr auto auto; align-items:center; text-align:left; gap:6px; width:100%; padding:8px; }
textarea { width:100%; resize: vertical; }
[aria-pressed=true] { background: var(--accent-soft); color: var(--accent-ink); border-color:var(--accent); }
.periods { max-height: 88px; overflow: auto; }
@media (max-width: 1020px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } .panels { grid-template-columns:minmax(0, 1fr); } }
</style>
