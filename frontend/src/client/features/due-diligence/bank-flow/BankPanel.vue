<script setup lang="ts">
import { computed, ref, onDeactivated } from 'vue'
import type { CaseView, SaveReview } from '../types'
import ReviewTabs from '../ReviewTabs.vue'
import AccountEditor from './AccountEditor.vue'
import TransactionReview from './TransactionReview.vue'
import { type Flow, money, role, name } from './types'
const props = defineProps<{ record: CaseView; flow: Flow; disabled: boolean; save: SaveReview }>()
defineEmits<{ materials: [] }>()
const tab = ref('账户概览')
const edit = ref(false)
const focusId = ref('')
const account = ref('')
const chosen = computed(() => props.flow.accounts.filter(a => a.selected))
const peak = computed(() => Math.max(1,...props.flow.monthly.flatMap(m => [+m.income,+m.expense])))
function details(id = '', aid = '') {
  focusId.value = id
  account.value = aid
  tab.value = '明细复核'
}
function switchTab(next: string) {
  focusId.value = account.value = ''
  tab.value = next
}
onDeactivated(() => { edit.value = false })
</script>
<template>
  <section class="dd-stack bank" aria-label="流水分析">
    <ReviewTabs :model-value="tab" secondary label="流水分析内容" :items="['账户概览','收支趋势','交易对手','明细复核','风险核验']" @update:model-value="switchTab" />
    <div v-if="!flow.accounts.length" class="dd-card">
      <h2>暂无可分析的流水</h2>
      <p>请添加含户名、账号、交易日期和收支金额的银行对账单。个人经营账户需先核实授权。</p>
      <p v-for="warning in flow.warnings" :key="warning">{{ warning }}</p>
      <button class="button" @click="$emit('materials')">返回材料识别</button>
    </div>
    <template v-else>
      <div class="dd-card-title">
        <div><strong>已选 {{ chosen.length }} / {{ flow.accounts.length }} 个账户</strong>
          <p class="small muted">全部已提供期间 · 人民币元 · 个人交易确认后计入经营收支</p></div>
        <div class="dd-actions">
          <button v-if="flow.pending && tab !== '明细复核'" class="text-button" @click="details()">{{ flow.pending }} 笔待确认 →</button>
          <button class="button" :disabled="disabled" @click="edit = true">账户与报告范围</button>
        </div>
      </div>
      <button v-if="(flow.risk_count || flow.warning_count) && tab !== '风险核验'" class="dd-notice flag" @click="tab = '风险核验'">
        {{ flow.warning_count }} 项材料提示 · {{ flow.risk_count }} 笔交易需核对　查看风险 →
      </button>
      <template v-if="tab === '账户概览'">
        <div class="figures">
          <div v-for="(label,k) in { income:'经营净回款', expense:'经营净支出', net:'经营收支净额', corporate_share:'公账回款占比' }" :key="k">
            <span class="small muted">{{ label }}</span>
            <strong>{{ chosen.length ? money(flow[k]) : '—' }}{{ k === 'corporate_share' && flow[k] ? '%' : '' }}</strong>
          </div>
        </div>
        <div class="dd-card">
          <h2>账户收支</h2>
          <p class="small muted">账户明细保留互转。原始收付按有效流水去重，经营收支按已核实用途和退款计算。</p>
          <div class="scroll"><table>
            <thead><tr><th>账户及范围</th><th>覆盖期间</th><th>原始流入 / 流出</th><th>经营收款 / 支出</th><th>月均流入 / 流出</th><th>日均余额</th><th>明细</th></tr></thead>
            <tbody><tr v-for="a in flow.accounts" :key="a.id">
              <td><b>{{ a.owner }}</b><br>{{ a.bank }} {{ a.masked }}<br><span class="small muted">{{ a.selected && a.role === 'personal' ? '个人经营' : role[a.role] }} · {{ a.selected ? '已选' : '未选' }} {{ a.own ? '· 我行' : '' }}</span></td>
              <td>{{ a.start || '—' }} 至<br>{{ a.end || '—' }}<br>{{ a.complete_months.length }} 个完整月</td>
              <td>{{ money(a.raw_in) }}<br>{{ money(a.raw_out) }}</td>
              <td>{{ a.selected ? money(a.income) : '—' }}<br>{{ a.selected ? money(a.expense) : '—' }}</td>
              <td>{{ money(a.avg_in) }}<br>{{ money(a.avg_out) }}</td>
              <td>{{ money(a.daily_average) }}</td>
              <td><button class="text-button" @click="details('',a.id)">{{ a.count }} 笔 →</button><br>{{ a.pending }} 待确认</td>
            </tr></tbody>
          </table></div>
          <p v-if="flow.accounts.some(a => a.warnings.length)" class="small muted">部分账户缺少核验依据，详见风险核验。缺月不补零，日均余额需要连续记录和期初余额。</p>
        </div>
        <div class="dd-card">
          <h2>报告采用</h2>
          <p class="small muted">调查基准日 {{ flow.anchor }} · 销售核实窗口 {{ flow.window[0] }} 至 {{ flow.window.at(-1) }} · 已填人工值优先</p>
          <p v-if="!Object.keys(flow.report).length">暂无满足完整期间和归属条件的自动填充值。</p>
          <p v-for="(v,k) in flow.report" :key="k">{{ k === 'is_已提供银行流水' ? '近 12 个月流水已提供' : k + ' · ' + v }} {{ k in record.draft.manual ? '（已人工覆盖）' : '' }}</p>
          <p v-if="flow.stale.length" class="dd-notice">请复核人工填写的{{ flow.stale.join('、') }}</p>
        </div>
      </template>
      <div v-else-if="tab === '收支趋势'" class="dd-card">
        <h2>每月收支</h2>
        <p v-if="!flow.monthly.length">请先核实账户范围。</p>
        <div v-else class="scroll"><table>
          <thead><tr><th>月份</th><th>原始流入</th><th>原始流出</th><th>经营净回款 / 支出</th><th>净额</th><th>待确认</th></tr></thead>
          <tbody><tr v-for="m in flow.monthly" :key="m.period">
            <td>{{ m.period }}</td><td>{{ money(m.raw_in) }}</td><td>{{ money(m.raw_out) }}</td>
            <td><div class="bars"><span :style="{width: (+m.income / peak * 100) + '%'}"></span>{{ money(m.income) }}</div>
              <div class="bars out"><span :style="{width: (+m.expense / peak * 100) + '%'}"></span>{{ money(m.expense) }}</div></td>
            <td>{{ money(m.net) }}</td><td>{{ m.pending }}</td>
          </tr></tbody>
        </table></div>
        <p class="small muted">仅列已见明细或有覆盖依据的月份。已关联退款冲减原交易月份，原始收付仍按记账日期展示。</p>
      </div>
      <template v-else-if="tab === '交易对手'">
        <div v-for="group in flow.leaders" :key="group.direction" class="dd-card">
          <h2>经营{{ group.direction }} · 前五大对手占比 {{ group.top_share ? group.top_share + '%' : '—' }}</h2>
          <p class="small muted">仅统计已确认的净额，展示前 20 名。未知对手金额 {{ money(group.unknown) }} 元。</p>
          <div class="scroll" v-if="group.rows.length"><table><thead><tr><th>对手</th><th>金额</th><th>占比</th></tr></thead>
            <tbody><tr v-for="r in group.rows" :key="r.other"><td>{{ r.other }}</td><td>{{ money(r.amount) }}</td><td>{{ r.share }}%</td></tr></tbody>
          </table></div>
        </div>
      </template>
      <TransactionReview v-else-if="tab === '明细复核'" :flow="flow" :record="record" :focus-id="focusId" :account="account" :save="save" :disabled="disabled" @scope="edit = true" />
      <div v-else class="dd-card">
        <h2>材料及账户核验</h2>
        <p v-for="(w,i) in flow.warnings" :key="i" class="dd-notice">{{ w }}</p>
        <div v-for="a in flow.accounts" :key="a.id">
          <strong>{{ name(a) }}</strong>
          <p v-for="w in a.warnings" :key="w">{{ w }}</p>
          <p class="muted small">{{ a.sources.join('、') }}</p>
        </div>
        <h2>逐笔核对 · {{ flow.risk_count }} 笔</h2>
        <p class="small muted">列出前 30 笔。其余记录可在明细复核中按状态和账户筛选。</p>
        <div v-for="risk in flow.risks" :key="risk.id" class="dd-card-title">
          <span>{{ risk.message }}</span><button class="text-button" @click="details(risk.id)">{{ risk.source }} →</button>
        </div>
      </div>
    </template>
    <AccountEditor v-if="edit" :flow="flow" :save="save" :disabled="disabled" @close="edit = false" />
  </section>
</template>
<style scoped>
.bank { grid-template-columns:minmax(0,1fr); line-height:1.6; font-variant-numeric:tabular-nums; }
.bank :deep(.option) { padding:5px 12px; font-size:14px; border:1px solid var(--border); border-radius:6px; background:var(--surface); }
.bank :deep(.option[aria-pressed=true]) { color:var(--accent-ink); border-color:var(--accent); background:var(--selection); }
.flag { text-align:left; color:var(--accent-ink); }
.figures { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; }
.figures div { padding:16px; border:1px solid var(--border); border-radius:9px; background:var(--surface); }
.figures strong { display:block; font-size:clamp(16px,1.5vw,23px); overflow-wrap:anywhere; }
.bank :deep(.scroll) { overflow:auto; max-height:60vh; }
.bank :deep(table) { width:100%; border-collapse:separate; border-spacing:0; font-size:14px; }
.bank :deep(:is(td,th)) { min-width:105px; padding:9px; text-align:right; border-bottom:1px solid var(--border); }
.bank :deep(th) { position:sticky; top:0; background:var(--sidebar); z-index:2; }
.bank :deep(:is(td,th):first-child) { text-align:left; position:sticky; left:0; z-index:1; min-width:76px; background:var(--surface); }
.bank :deep(th:first-child) { background:var(--sidebar); z-index:3; }
.bars { position:relative; min-width:145px; isolation:isolate; margin:3px 0; }
.bars span { position:absolute; left:0; inset-block:0; background:var(--accent); opacity:.18; z-index:-1; }
.out span { background:var(--muted); }
@media(max-width:850px) { .figures { grid-template-columns:repeat(2,minmax(0,1fr)); } }
</style>
