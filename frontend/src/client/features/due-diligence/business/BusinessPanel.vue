<script setup lang="ts">
import { ref, watch, onDeactivated } from 'vue'
import type { CaseView, SaveReview, Material } from '../types'
import CaseDialog from '../CaseDialog.vue'
import MaterialPreview from '../MaterialPreview.vue'
import ReviewTabs from '../ReviewTabs.vue'
import { money } from '../bank-flow/types'
import { ranking, type Business, type Evidence, type Source, type Contract } from './types'
import BusinessList from './BusinessList.vue'
import AllocationEditor from './AllocationEditor.vue'

const props = defineProps<{ record: CaseView; summary: Business; save: SaveReview; disabled: boolean }>()
defineEmits<{ materials: [] }>()
const tab = ref('经营概览')
const mode = ref('全部来源')
const selected = ref<Contract>()
const editing = ref<Source>()
const preview = ref<{ material: Material; locator: string }>()
const basis = ref(props.summary.basis)
const year = ref(props.summary.year)
const saving = ref(false)
const error = ref('')
function show(ref: Evidence) {
  const material = props.record.materials.find(m => m.id === ref.material_id)
  if (material) preview.value = { material, locator: ref.locator }
}
function verify(contract?: Contract, filter = '全部来源') {
  selected.value = contract
  mode.value = filter
  tab.value = '三方核验'
}
function close() {
  editing.value = undefined
  preview.value = undefined
}
onDeactivated(close)
watch(() => props.record.revision, () => {
  close()
  selected.value = undefined
  basis.value = props.summary.basis
  year.value = props.summary.year
})
async function adopt() {
  if (saving.value || props.disabled) return
  saving.value = true
  try {
    const ok = await props.save({ review_actions: [{ op: 'business.rank', basis: basis.value, year: year.value }] })
    error.value = ok ? '' : '未能保存，请核对排名期间和案件修订。'
  } finally { saving.value = false }
}
</script>
<template>
  <section class="dd-stack business" aria-label="经营分析">
    <ReviewTabs v-model="tab" secondary label="经营分析内容" :items="['经营概览','购销合同','经营发票','上下游','三方核验','综合核验']" />
    <p v-if="summary.invalid" class="dd-notice flag">{{ summary.invalid }} 组分配已因核实依据变化退出统计。
      <button class="text-button" @click="verify(undefined, '失效分配')">查看失效分配</button>
    </p>
    <div v-if="tab === '经营概览'" class="dd-stack">
      <div class="dd-card-title">
        <div><h2>购销与结算</h2><p class="muted small">仅按已提供材料核对 · 人民币元 · 全部期间</p></div>
        <button class="button" @click="$emit('materials')">补充材料</button>
      </div>
      <div class="figures">
        <button v-for="(label,k) in { contract_count:'合同', invoice_count:'去重后票据', matched:'票款可比合同', unassigned:'待分配来源' }" :key="k"
          class="dd-card" @click="k === 'unassigned' ? verify(undefined,'未分配完毕') : tab = k === 'invoice_count' ? '经营发票' : '购销合同'">
          <span>{{ label }}</span><strong>{{ summary[k] }}</strong>
        </button>
      </div>
      <p v-if="!summary.contract_count" class="dd-notice">尚无可核对的购销合同。请补充含合同编号、买卖双方及金额约定的材料。</p>
      <div v-for="direction in ['销售','采购']" :key="direction" class="dd-card dd-stack">
        <strong>{{ direction }} · {{ direction === '销售' ? '客户回款' : '供应商付款' }}</strong>
        <div class="scroll"><table>
          <thead><tr><th>核验依据</th><th>有效总额</th><th>尚未分配</th></tr></thead>
          <tbody><tr v-for="(label,k) in {invoice:'净开票额（含税）',transaction:'已确认经营收付'}" :key="k">
            <td>{{ label }}</td><td>{{ money(summary.totals[k+direction+'available']) }}</td><td>{{ money(summary.totals[k+direction+'remaining']) }}</td>
          </tr></tbody>
        </table></div>
      </div>
      <p class="small muted">发票与流水分别归集。仅有不含税金额的 {{ summary.net_only }} 笔发票单列核对。票款进度无法证明交付或逾期。</p>
      <div v-if="summary.warning_count" class="dd-notice">
        <strong>材料提示 {{ summary.warning_count }} 项</strong>
        <p v-for="(msg,i) in summary.warnings" :key="i">{{ msg }}</p>
      </div>
    </div>
    <BusinessList v-else-if="tab === '购销合同'" v-slot="{ rows }" kind="contracts" :record="record">
      <article v-for="c in rows" :key="c.id" class="dd-card dd-stack">
        <div class="dd-card-title">
          <strong>{{ c.direction || '方向待核' }} · {{ c.number || '未编号' }} · {{ c.other }} · {{ c.product }}</strong>
          <button class="button" :disabled="!!c.issue" @click="verify(c)">核对票款</button>
        </div>
        <p>{{ c.signed || '签约日待核' }} · {{ c.basis }} · {{ c.total ? money(c.total) + ' 元' : '总额待核' }} {{ c.validity }}</p>
        <div class="metrics">
          <div>已开票 <strong>{{ money(c.invoiced) }}</strong>{{ c.invoiced_pct ? c.invoiced_pct+'%' : '进度待核' }}</div>
          <div>已结算 <strong>{{ money(c.paid) }}</strong>{{ c.paid_pct ? c.paid_pct+'%' : '进度待核' }}</div>
          <div>票款差额 <strong>{{ money(c.difference) }}</strong>开票减结算</div>
        </div>
        <p class="small">{{ c.terms }} {{ c.due }} · {{ c.fulfilment }}</p>
        <p v-if="c.warnings.length" class="dd-notice">{{ c.warnings.join(' · ') }}</p>
        <div class="dd-actions"><button v-for="r in c.refs" :key="r.id+r.locator" class="text-button" @click="show(r)">{{ r.file_name }} · {{ r.locator }}</button></div>
      </article>
    </BusinessList>
    <BusinessList v-else-if="tab === '经营发票'" v-slot="{ rows }" kind="invoices" :record="record">
      <div class="scroll"><table>
        <thead><tr><th>发票 / 日期</th><th>对手 / 标的</th><th>票面不含税</th><th>冲红后税额</th><th>有效价税合计</th><th>核验 / 原件</th></tr></thead>
        <tbody><tr v-for="i in rows" :key="i.id">
          <td>{{ i.number }}<br>{{ i.date }}</td><td>{{ i.direction }} {{ i.other }}<br>{{ i.product }}</td>
          <td>{{ money(i.face_amount) }}<p v-if="i.face_gross" class="small muted">票面含税 {{ money(i.face_gross) }}</p></td><td>{{ i.excluded ? '—' : money(i.tax) }}</td><td>{{ i.excluded ? '—' : money(i.gross) }}</td>
          <td>{{ i.excluded || i.contract || '待核合同' }}<br>
            <details v-if="i.lines.length">
              <summary>商品明细（{{ i.lines.length }}）</summary>
              <p v-for="(line,index) in i.lines" :key="index">
                {{ line.line_no }} · {{ line.product }} {{ line.units }} × {{ line.price || '单价待核' }} · 不含税 {{ money(line.amount) }} 元
              </p>
            </details>
            <button v-for="r in i.refs" :key="r.id+r.locator" class="text-button" @click="show(r)">{{ r.file_name }} · {{ r.locator }}</button>
          </td>
        </tr></tbody>
      </table></div>
    </BusinessList>
    <template v-else-if="tab === '上下游'">
      <div class="dd-card dd-stack">
        <strong>报告排名依据</strong>
        <div class="dd-actions">
          <button v-for="(label,k) in ranking" :key="k" class="button" :aria-pressed="basis===k" @click="basis=k">{{ label }}</button>
        </div>
        <div class="dd-actions">
          <button v-for="y in ['',...summary.years]" :key="y" class="button" :aria-pressed="year===y" @click="year=y">{{ y || '全部期间' }}</button>
          <button class="button button-primary" :disabled="disabled || saving || (basis===summary.basis && year===summary.year)" @click="adopt">采用并更新排名</button>
        </div>
        <p v-if="error" role="alert" class="field-error">{{ error }}</p>
      </div>
      <p>当前采用 {{ summary.year || '全部期间' }} · {{ ranking[summary.basis] }} · 已提供材料前五名</p>
      <article v-for="(leaders,dir) in summary.leaders" :key="dir" class="dd-card dd-stack">
        <strong>{{ dir === '销售' ? '客户' : '供应商' }}</strong>
        <p v-if="!leaders.length" class="muted">暂无可排名数据</p>
        <div v-for="(r,i) in leaders" :key="i" class="dd-card-title">
          <div>{{ i+1 }}　{{ r.other }}<p class="small muted">{{ r.months.length }} 个活跃月 · {{ r.products.join('、') }}</p></div>
          <strong>{{ money(r.amount) }} 元</strong>
        </div>
      </article>
    </template>
    <template v-else-if="tab === '三方核验'">
      <ReviewTabs v-model="mode" secondary label="来源范围" :items="['全部来源','未分配完毕','失效分配']" />
      <BusinessList v-if="mode==='失效分配'" v-slot="{rows}" kind="invalid" :record="record">
        <div v-for="r in rows" :key="r.source_id" class="dd-card">
          <strong>{{ r.other }} · {{ r.number }} · 原修订 {{ r.revision }}</strong>
          <p>{{ r.reason }}</p>
          <p v-for="a in r.allocations" :key="a.contract_id">{{ a.number }} · {{ money(a.amount_yuan) }} 元</p>
        </div>
      </BusinessList>
      <div v-else class="workspace">
        <aside class="dd-stack">
          <div class="dd-card-title"><strong>购销合同</strong><button class="text-button" @click="selected=undefined">全部</button></div>
          <BusinessList v-slot="{rows}" kind="contracts" :record="record" :size="6">
            <button v-for="c in rows" :key="c.id" class="dd-card choice" :aria-pressed="selected?.id===c.id" :disabled="!!c.issue" @click="selected=c">
              <b>{{ c.number }} · {{ c.other }}</b><span>{{ c.direction }} · {{ money(c.total) }} 元</span>
              <span v-if="c.issue">{{ c.issue }}</span>
            </button>
          </BusinessList>
        </aside>
        <div class="dd-stack">
          <strong>{{ selected ? selected.number + ' · 已分配及同对手候选' : '发票与经营收付款' }}</strong>
          <p v-if="selected" class="small muted">已开票 {{ money(selected.invoiced) }} 元 · 已结算 {{ money(selected.paid) }} 元</p>
          <BusinessList :key="mode+(selected?.id ?? '')" v-slot="{rows}" kind="allocations" :record="record" :contract="selected?.id" :unassigned="mode==='未分配完毕'">
            <article v-for="s in rows" :key="s.id" class="dd-card dd-stack">
              <div class="dd-card-title">
                <div><strong>{{ s.source_kind==='invoice' ? '发票' : '流水' }} · {{ s.other || '对手待核' }} · {{ money(s.available) }} 元</strong>
                  <p class="small muted">{{ s.date }} · {{ s.number }} · {{ s.direction }} · {{ s.basis }} {{ s.memo }}</p>
                </div>
                <button class="button" :disabled="disabled" @click="editing=s">核实分配</button>
              </div>
              <p>{{ s.method }} · {{ s.reason }}</p>
              <div v-for="a in s.allocations" :key="a.contract_id" class="dd-card-title"><span>{{ a.number }}</span><b>{{ money(a.amount_yuan) }} 元</b></div>
              <strong>未分配 {{ money(s.remaining) }} 元</strong>
              <div class="dd-actions"><button v-for="r in s.refs" :key="r.id+r.locator" class="text-button" @click="show(r)">{{ r.file_name }} · {{ r.locator }}</button></div>
            </article>
          </BusinessList>
        </div>
      </div>
    </template>
    <BusinessList v-else v-slot="{rows}" kind="cross_checks" :record="record">
      <article v-for="(r,i) in rows" :key="i" class="dd-card dd-stack">
        <strong>{{ r.period }} · {{ r.label }}与{{ r.other }}</strong>
        <p>{{ money(r.value) }} 元 / {{ money(r.other_value) }} 元</p>
        <p v-if="r.reason" class="muted">{{ r.reason }}</p>
        <p v-else>差额 {{ money(r.difference) }} 元</p>
      </article>
    </BusinessList>
    <AllocationEditor v-if="editing" :source="editing" :record="record" :disabled="disabled" :save="save" @close="editing=undefined" />
    <CaseDialog v-if="preview" wide title="核对经营凭证" @close="preview=undefined">
      <MaterialPreview :case-id="record.id" :material="preview.material" :locator="preview.locator" />
    </CaseDialog>
  </section>
</template>
<style scoped>
.business { font-variant-numeric: tabular-nums; overflow-wrap:anywhere; }
.figures,.metrics,.workspace { display:grid; gap:12px; grid-template-columns:repeat(4,minmax(0,1fr)); }
.figures button,.choice { text-align:left; color:inherit; cursor:pointer; }
.choice span { display:block; margin-top:4px; }
.figures button:hover,.choice:hover { border-color:var(--accent); }
.metrics { grid-template-columns:repeat(3,minmax(0,1fr)); color:var(--muted); font-size:13px; }
.figures strong,.metrics strong { display:block; color:var(--accent-ink); font-size:21px; margin:6px 0; }
.workspace { grid-template-columns:minmax(240px, .85fr) minmax(0,2fr); align-items:start; }
.business button[aria-pressed=true] { background:var(--selection); color:var(--accent-ink); border-color:var(--accent); }
.scroll { overflow:auto; }
table { width:100%; border-collapse:collapse; text-align:right; white-space:nowrap; }
td,th { padding:10px; border-bottom:1px solid var(--border); }
td:first-child,th:first-child,td:has(.text-button) { text-align:left; }
td .text-button { display:block; }
@media(max-width:850px) { .workspace { grid-template-columns:minmax(0,1fr); } .figures,.metrics { grid-template-columns:repeat(2,minmax(0,1fr)); } }
</style>
