<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import ReviewTabs from '../ReviewTabs.vue'
import type { CaseView, SaveReview } from '../types'
import type { Check, ValidationSummary } from '../review/types'
import References from '../review/References.vue'
import ReviewList from '../review/ReviewList.vue'
import DecisionDialog from '../review/DecisionDialog.vue'
import '../review/review.css'
const props = defineProps<{ active:boolean; record: CaseView; summary:ValidationSummary; disabled:boolean; save:SaveReview }>()
defineEmits<{jump:[tab:string]; materials:[]}>()
const tab = ref('概览')
const selected = ref<Check>()
const editing = ref<Check>()
const evidence = ref(false)
const filters = reactive({ category:'',period:'',status:'',review:'' })
const outcomes = ['一致','存在差异','待核实','不可比','资料不足']
const summary = computed(()=>props.summary.overview)
const sections = computed(()=>({
  category:props.summary.categories, period:Object.fromEntries(summary.value.periods.map(p=>[p,p])),
  status:Object.fromEntries(outcomes.map(s=>[s,s])),
  review:Object.fromEntries(['未复核','已核实','待补件','不适用','已失效'].map(s=>[s,s])),
}))
const labels = { category:'维度',period:'期间',status:'结果',review:'复核' }
function list(status='', review='') {
  Object.assign(filters,{category:'',period:'',status,review})
  tab.value='校验清单'
}
function open(r:Check) {
  selected.value=r
  evidence.value=false
}
watch(tab,()=>{ selected.value=undefined })
watch(()=>props.record.revision,()=>{ selected.value=undefined; editing.value=undefined })
</script>
<template>
  <section class="dd-card dd-stack dd-investigation" aria-label="交叉校验">
    <header class="dd-card-title">
      <div><h2>交叉校验</h2><p class="small muted">{{ record.company_name }} · {{ summary.rule_count }} 条规则 · {{ summary.total }} 个事项</p></div>
      <button v-if="selected" class="button" @click="selected=undefined">返回清单</button>
      <button v-else-if="tab==='概览'" class="button button-primary" @click="list()">查看校验清单</button>
      <button v-else class="button" @click="$emit('materials')">补充材料</button>
    </header>
    <ReviewTabs v-model="tab" label="交叉校验内容" :items="['概览','校验清单','收入四方校验','待补件']" />
    <template v-if="active && selected">
      <div class="dd-card-title"><h3>{{ selected.code }}　{{ selected.title }}　{{ selected.period }}</h3><strong>{{ selected.status }} · {{ selected.review }}</strong></div>
      <div class="grid-wrap"><table>
        <thead><tr><th>来源</th><th>核对值</th></tr></thead>
        <tbody><tr v-for="(s,i) in selected.sources" :key="i"><td>{{ s.label }}</td><td>{{ s.value===null ? '缺少依据' : s.value+s.unit }}</td></tr></tbody>
      </table></div>
      <p v-if="selected.difference!==null" class="dd-notice">差额 {{ selected.difference }} 元　<span v-if="selected.rate!==null">差异率 {{ selected.rate }}%　</span>{{ selected.formula }}</p>
      <p>{{ selected.reason_hint }}　{{ selected.advice }}</p>
      <p v-if="selected.reason" class="dd-notice">{{ selected.review }} · {{ selected.reason }}</p>
      <div class="dd-row">
        <button class="button button-primary" :disabled="disabled" @click="editing=selected">复核事项</button>
        <button class="button" @click="evidence=!evidence">{{ evidence?'收起依据':'原文对照' }}</button>
        <button class="text-button" @click="$emit('materials')">补充材料</button>
      </div>
      <References v-if="evidence" validation :record="record" :target="selected.id" />
      <div class="dd-row"><span class="muted">前往核对</span>
        <button v-for="name in ['基础尽调','财务概览','税务分析','流水分析','经营分析','征信分析']" :key="name" class="text-button" @click="$emit('jump',name)">{{ name }}</button>
      </div>
      <DecisionDialog v-if="editing" :item="editing" :save="save" :disabled="disabled" :record="record" @close="editing=undefined" />
    </template>
    <template v-else-if="active">
      <template v-if="tab==='概览'">
        <div class="stats">
          <button @click="list()">本期核验事项<strong>{{ summary.total }} 项</strong></button>
          <button v-for="k in outcomes.slice(0,3)" :key="k" @click="list(k)">{{ k }}<strong :class="{attention:k!=='一致' && summary.counts[k]}">{{ summary.counts[k] || 0 }} 项</strong></button>
        </div>
        <div class="bar" aria-hidden="true"><span v-for="k in outcomes" :key="k" :style="{flex:summary.counts[k]||0}" /></div>
        <div class="dd-row">
          <button v-for="k in outcomes.slice(3)" :key="k" class="text-button" @click="list(k)">{{ k }} {{ summary.counts[k] || 0 }} 项</button>
          <button v-for="(count,k) in props.summary.review_summary" :key="k" class="text-button" @click="list('',String(k))">{{ k }} {{ count }} 项</button>
        </div>
        <p v-if="props.summary.evaluation" class="dd-notice">{{ props.summary.evaluation }}</p>
        <h3>需要核实的差异</h3>
      </template>
      <div v-if="tab==='校验清单'" class="filters">
        <div v-for="(options,key) in sections" :key="key" class="dd-row">
          <span class="small muted">{{ labels[key] }}</span>
          <button :aria-pressed="!filters[key]" @click="filters[key]=''">全部</button>
          <button v-for="(name,k) in options" :key="k" :aria-pressed="filters[key]===k" @click="filters[key]=String(k)">{{ name }}</button>
        </div>
      </div>
      <ReviewList v-slot="{rows}" :key="tab" :record="record" kind="validation_items" :filters="tab==='概览'?{status:'存在差异'}:tab==='待补件'?{review:'待补件'}:tab==='收入四方校验'?{category:'B'}:filters">
        <div class="grid-wrap"><table><thead><tr><th>规则</th><th>核对项目</th><th>期间</th><th>结果</th><th>复核</th><th>查看</th></tr></thead>
          <tbody><tr v-for="r in rows" :key="r.id">
            <td>{{ r.code }}</td><td>{{ r.title }}<p v-if="r.reason" class="small muted">{{ r.reason }}</p></td><td>{{ r.period || '—' }}</td>
            <td :class="{attention:r.status==='存在差异'}">{{ r.status }}<p v-if="r.difference!==null">{{ r.difference }} 元</p></td>
            <td>{{ r.review }}</td><td><button class="text-button" @click="open(r)">查看详情 →</button></td>
          </tr></tbody>
        </table></div>
      </ReviewList>
    </template>
  </section>
</template>
<style scoped>
.bar { display:flex; height:8px; gap:3px; }
.bar span { border-radius:6px; background:var(--accent); }
.bar span:nth-child(2) { background:#bc502a; }
.bar span:nth-child(3) { background:#e7a054; }
.bar span:nth-child(4) { background:#476b8a; }
.bar span:nth-child(5) { background:var(--border); }
.filters button { padding:6px 10px; border-radius:6px; color:inherit; font-size:14px; }
.filters button[aria-pressed=true] { background:var(--selection); color:var(--accent-ink); }
</style>
