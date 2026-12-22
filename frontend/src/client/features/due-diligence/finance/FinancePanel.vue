<script setup lang="ts">
import { computed, ref } from 'vue'
import { TriangleAlert } from '@lucide/vue'
import type { CaseView } from '../types'
import ReviewTabs from '../ReviewTabs.vue'
import StatementEditor from './StatementEditor.vue'
import { scopeName, type Cell, type SaveFinance } from './types'

const props = defineProps<{ record: CaseView; disabled: boolean; save: SaveFinance }>()
defineEmits<{ materials: [] }>()
const tab = ref('财务概览')
const viewed = ref('')
const year = ref('')
const editing = ref<Cell>()
const finance = computed(() => props.record.modules?.finance)
const names = computed(() => Object.keys(finance.value?.scopes ?? {}))
const available = computed(() => names.value.filter(name => finance.value?.scopes[name].periods.length))
const notesOnly = computed(() => Object.entries(finance.value?.scopes ?? {}).filter(([, item]) => !item.periods.length))
const key = computed(() => {
  const adopted = finance.value?.report_scope
  if (available.value.includes(viewed.value)) return viewed.value
  return adopted && available.value.includes(adopted) ? adopted : available.value[0] ?? ''
})
const scope = computed(() => finance.value?.scopes[key.value])
const period = computed(() => scope.value?.periods.includes(year.value) ? year.value : scope.value?.periods[0])
const metrics = computed(() => scope.value?.metrics.filter(m => m.period === period.value) ?? [])
const cards = computed(() => ['营业收入', '毛利率', '资产负债率', '经营活动产生的现金流量净额'].map(label => {
  const item = metrics.value.find(m => m.label === label)
  return { name: label.startsWith('经营') ? '经营现金流净额' : label, value: item?.value != null
    ? item.unit === '元' ? Number(item.value).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + ' 元' : item.value + item.unit : '—' }
}))
const tables = computed(() => {
  const result = new Map<string, Map<string, Cell[]>>()
  for (const cell of scope.value?.cells ?? []) {
    if (!result.has(cell.statement)) result.set(cell.statement, new Map())
    const rows = result.get(cell.statement)!
    if (!rows.has(cell.label)) rows.set(cell.label, [])
    rows.get(cell.label)!.push(cell)
  }
  return result
})
const evidence = computed(() => new Map(props.record.evidence.map(e => [e.evidence_id, e])))
function source(id: string) {
  const e = evidence.value.get(id)
  return e ? e.file_name + ' · ' + e.locator + '　' + e.text : '人工核定'
}
function inspect(label: string, when: string) {
  editing.value = scope.value?.cells.find(c => c.period === when && c.label === label)
}
</script>
<template>
  <section class="dd-stack finance" aria-label="财务分析">
    <ReviewTabs v-model="tab" secondary label="财务分析内容" :items="['财务概览', '三大报表', '指标分析', '风险核验']" />
    <div v-if="!scope" class="dd-card">
      <h2>暂无可分析的报表</h2>
      <p>请添加财务报表、现金流量表、审计报告或财务报表附注，并完成材料识别。</p>
      <p v-for="warning in finance?.warnings" :key="warning">{{ warning }}</p>
      <button class="button" @click="$emit('materials')">返回材料识别</button>
    </div>
    <template v-else>
      <div class="dd-card-title">
        <div v-if="available.length > 1" class="dd-actions" role="group" aria-label="查看口径">
          <span class="small muted">查看口径</span>
          <button v-for="name in available" :key="name" class="option" :aria-pressed="key === name"
            @click="viewed = name">{{ scopeName(name, names) }}</button>
        </div>
        <div class="dd-actions">
          <span class="small">报告采用 · {{ finance.report_scope ? scopeName(finance.report_scope, names) : '待选择' }}</span>
          <button v-if="key !== finance.report_scope" class="button button-primary" :disabled="disabled"
            @click="save({ report_scope: key })">将{{ scopeName(key, names) }}用于报告</button>
        </div>
        <div v-if="tab === '财务概览' || tab === '指标分析'" class="dd-actions" :class="{ 'period-row': available.length > 1 }">
          <span class="small muted">报表期间</span>
          <button v-for="p in scope.periods" :key="p" class="option" :aria-pressed="p === period" @click="year = p">{{ p }}</button>
        </div>
      </div>
      <div v-if="scope.warnings.length || scope.risks.length || scope.missing.length" class="warning">
        <TriangleAlert :size="18" />
        <div>
          <strong>{{ scope.risks.length }} 项风险提示 · {{ scope.missing.length }} 项待补资料</strong>
          <p v-for="message in scope.warnings" :key="message">{{ message }}</p>
          <p v-if="scope.missing.length">请补充 {{ scope.missing.join('、') }}</p>
        </div>
        <button v-if="tab !== '风险核验'" class="text-button" @click="tab = '风险核验'">核验风险 →</button>
      </div>
      <template v-if="tab === '财务概览'">
        <div class="figures">
          <div v-for="card in cards" :key="card.name"><span class="small muted">{{ card.name }}</span><strong>{{ card.value }}</strong></div>
        </div>
        <div class="dd-card">
          <h2>综合评价 · {{ scopeName(key, names) }}各期</h2>
          <p>{{ scope.modules.at(-1)?.summary }}</p>
          <p v-if="scope.modules.at(-1)?.text">{{ scope.modules.at(-1)?.text }}</p>
          <p v-if="scope.model_error || !scope.modules.at(-1)?.text" class="muted small">指标已复算，AI 评价{{ scope.modules.at(-1)?.stale ? '待更新' : '未生成' }}。可点击「更新 AI 分析」。</p>
        </div>
      </template>
      <template v-else-if="tab === '三大报表'">
        <p class="small muted">点选金额可核对原件、修改或清空采用值。横线表示暂无可用金额。</p>
        <article v-for="[title, rows] in tables" :key="title" class="dd-card">
          <h2>{{ title }}</h2>
          <div class="scroll">
            <table>
              <thead><tr><th>科目</th><th v-for="p in scope.periods" :key="p">{{ p }}</th></tr></thead>
              <tbody><tr v-for="[label, cells] in rows" :key="label">
                <th>{{ label }}</th>
                <td v-for="cell in cells" :key="cell.period">
                  <button :aria-label="[cell.period, label, cell.value, cell.origin].join(' ')" @click="editing = cell">
                    {{ cell.value || '—' }} <small v-if="cell.origin !== '缺少'">{{ cell.origin }}</small>
                  </button>
                </td>
              </tr></tbody>
            </table>
          </div>
        </article>
      </template>
      <template v-else-if="tab === '指标分析'">
        <div v-for="group in scope.modules.slice(0, 7)" :key="group.name" class="dd-card">
          <h2>{{ group.name }}</h2>
          <p v-if="group.text">{{ group.text }}</p>
          <details v-for="m in metrics.filter(item => item.module === group.name)" :key="m.id">
            <summary>{{ m.label }} <b>{{ m.value === null ? '—' : m.value + m.unit }}</b></summary>
            <p class="muted">{{ m.formula }}　{{ m.reason }}</p>
            <button v-for="x in m.inputs" :key="x.label + x.period" class="text-button" @click="inspect(x.label, x.period)">
              {{ x.period }} {{ x.label }} · {{ x.value }}{{ x.unit }} ↗
            </button>
          </details>
        </div>
      </template>
      <template v-else>
        <p v-if="!scope.risks.length">当前口径未发现可核验的差异。缺失项目未按零处理。</p>
        <p v-if="scope.modules[7]?.text">{{ scope.modules[7].text }}</p>
        <article v-for="(risk, i) in scope.risks" :key="i" class="dd-card">
          <h2>{{ risk.period }} {{ risk.message }}</h2>
          <p v-if="risk.affected.length">影响指标 · {{ risk.affected.join('、') }}</p>
          <p>{{ risk.action }}</p>
          <div class="dd-actions">
            <button v-for="label in risk.labels" :key="label" class="text-button" @click="inspect(label, risk.period)">核对{{ label }} ↗</button>
          </div>
          <p v-for="id in risk.evidence_ids" :key="id" class="small muted">{{ source(id) }}</p>
        </article>
        <div v-if="scope.disclosures.length" class="dd-card"><h2>审计与附注</h2>
          <p v-for="id in scope.disclosures" :key="id">{{ source(id) }}</p>
        </div>
      </template>
      <StatementEditor v-if="editing" :cell="editing" :scope="key" :save="save" :record="record" :disabled="disabled" @close="editing = undefined" />
    </template>
    <details v-for="[name, notes] in notesOnly" :key="name" class="dd-card">
      <summary>{{ scopeName(name, names) }} · 仅有审计与附注，未参与计算（{{ notes.risks.length }} 项风险提示）</summary>
      <p v-for="warning in notes.warnings" :key="warning">{{ warning }}</p>
      <p v-for="(risk, i) in notes.risks" :key="i">{{ risk.period }} {{ risk.message }}　{{ risk.action }}</p>
      <p v-for="id in notes.disclosures" :key="id">{{ source(id) }}</p>
    </details>
    <details v-if="finance?.unassigned.length" class="dd-card">
      <summary>查看未参与计算的证据</summary>
      <p v-for="id in finance.unassigned" :key="id">{{ source(id) }}</p>
    </details>
  </section>
</template>
<style scoped>
.finance { grid-template-columns: minmax(0, 1fr); line-height: 1.65; font-variant-numeric: tabular-nums; }
.period-row { flex-basis: 100%; }
.option { padding: 5px 12px; border: 1px solid var(--border); background: var(--surface); border-radius: 6px; font-size: 14px; }
.option[aria-pressed=true] { border-color: var(--accent); color: var(--accent-ink); }
.warning { display: flex; align-items: center; gap: 12px; background: var(--error-soft); color: var(--accent-ink); padding: 14px 18px; border-radius: 8px; font-size: 14px; }
.warning > div { flex: 1; }
.figures { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 12px; }
.figures div { padding: 16px; background: var(--surface); border: 1px solid var(--border); border-radius: 9px; }
.figures strong { display: block; margin-top: 6px; font-size: clamp(16px,1.55vw,23px); overflow-wrap: anywhere; }
.scroll { overflow: auto; max-height: 60vh; }
table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 14px; }
th, td { padding: 6px 10px; text-align: right; border-bottom: 1px solid var(--border); }
th { font-weight: 500; background: var(--surface); }
thead th { position: sticky; top: 0; z-index: 2; background: var(--sidebar); }
th:first-child { position: sticky; left: 0; text-align: left; min-width: 108px; }
thead th:first-child { z-index: 3; }
td button { width: 100%; min-width: 132px; text-align: right; padding: 4px; }
td button:hover { background: var(--selection); }
small { color: var(--accent-ink); }
summary { cursor: pointer; }
summary b { float: right; }
details { font-size: 14px; }
details button { margin-right: 16px; }
@media(max-width: 850px) {
  .figures { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .warning { align-items: flex-start; flex-wrap: wrap; }
}
</style>
