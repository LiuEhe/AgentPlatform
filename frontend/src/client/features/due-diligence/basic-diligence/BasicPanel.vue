<script setup lang="ts">
import { computed, ref } from 'vue'
import ReviewTabs from '../ReviewTabs.vue'
import { fieldLabel, type CaseView, type SaveReview } from '../types'
import type { Fact } from '../review/types'
import References from '../review/References.vue'
import ReviewList from '../review/ReviewList.vue'
import DecisionDialog from '../review/DecisionDialog.vue'
import '../review/review.css'
const props = defineProps<{record:CaseView; disabled:boolean; save: SaveReview}>()
defineEmits<{ materials: []; jump:[tab:string] }>()
const tabs = ['企业概况','股权结构','实际控制人','授信申请','司法风险','原文依据']
const tab = ref('企业概况')
const data = computed(() => props.record.modules?.basic_diligence)
const editing = ref<Fact>()
const section = computed(() => tab.value==='企业概况' ? 'company' : 'application')
function value(key:string) {
  const fact = data.value?.fields.find(f=>f.key===key && !f.approval)
  return fact ? fact.value || '待核实' : '缺材料'
}
</script>
<template>
  <section class="dd-card dd-stack dd-investigation" aria-label="基础尽调">
    <header class="dd-card-title">
      <div><h2>企业档案</h2><p class="muted small">{{ record.company_name }} · {{ data?.count ?? 0 }} 条可用依据 · {{ data?.conflicts ?? 0 }} 项冲突</p></div>
      <button class="button" @click="$emit('materials')">补充材料</button>
    </header>
    <ReviewTabs v-model="tab" label="基础尽调内容" :items="tabs" />
    <template v-if="data">
      <div v-if="tab==='企业概况'" class="stats">
        <button @click="tab='原文依据'">注册资本<strong>{{ value('注册资本') }}</strong></button>
        <button @click="tab='股权结构'">章程出资表<strong>{{ data.totals.length }} 份</strong></button>
        <button @click="tab='授信申请'">授信申请<strong>{{ value('申请授信额度') }}</strong></button>
        <button @click="tab='司法风险'">司法查询<strong>{{ data.missing.some(m=>m.includes('司法')) ? '待补件' : '查看依据' }}</strong></button>
      </div>
      <p v-if="data.evaluation" class="dd-notice">{{ data.evaluation }}</p>
      <template v-if="tab==='股权结构'">
        <p v-for="t in data.totals" :key="t.material_id">{{ t.file }} · 比例合计 {{ t.ratio ? t.ratio+'%' : '待核实' }} · 认缴合计 {{ t.capital ? t.capital+' 元' : '待核实' }}</p>
        <ReviewList v-slot="{rows}" :record="record" kind="basic_shareholders">
          <div class="ownership">
            <div v-for="s in rows" :key="s.ids[0]" class="branch">{{ s.股东名称 }} <strong>{{ s.出资比例 || '待核实' }}</strong></div>
            <div class="company">{{ record.company_name }}</div>
          </div>
          <div class="grid-wrap"><table><thead><tr><th>股东 / 依据</th><th>认缴</th><th>实缴</th><th>比例</th><th>出资期限</th></tr></thead>
            <tbody><tr v-for="s in rows" :key="s.ids[0]">
              <td><button class="text-button" @click="editing=s.fact">{{ s.股东名称 }} · {{ s.fact.review }} →</button><p class="muted small">{{ s.file }}</p></td><td>{{ s.认缴出资额 || '—' }}</td><td>{{ s.实缴出资额 || '—' }}</td><td>{{ s.出资比例 || '—' }}</td><td>{{ s.出资期限 || '—' }}</td>
            </tr></tbody></table></div>
        </ReviewList>
        <button class="text-button" @click="tab='原文依据'">查看出资原文</button>
      </template>
      <References v-else-if="tab==='原文依据'" :record="record" />
      <template v-else-if="tab==='企业概况' || tab==='授信申请'">
        <div class="grid-wrap"><table><thead><tr><th>事项</th><th>原件候选</th><th>当前值</th><th>核验结果</th></tr></thead>
          <tbody><tr v-for="f in data.fields.filter(x=>x.group===section)" :key="f.id">
            <td>{{ fieldLabel(f.label) }}</td>
            <td><p v-for="o in f.options" :key="o.id">{{ o.value }} <span class="muted small">· {{ o.file }}</span></p></td>
            <td>{{ f.value || '待核实' }}</td>
            <td><span v-if="f.approval" class="muted">审批条件 · 仅供参考</span>
              <button v-else class="text-button" :class="{attention:f.conflict && f.review!=='已核实'}" @click="editing=f">{{ f.review!=='未复核'?f.review:f.conflict?'处理冲突':'核实字段' }} →</button>
            </td>
          </tr></tbody></table></div>
        <p v-if="!data.fields.some(f=>f.group===section)" class="muted">未找到可采用的{{ tab }}依据，请补充资料。</p>
        <button v-if="tab==='授信申请'" class="text-button" @click="$emit('jump','交叉校验')">核对申请与建档金额 →</button>
      </template>
      <template v-else>
        <p class="muted">{{ tab==='实际控制人' ? '身份与控制关系分别核实，征信授权请到征信分析确认。' : '按原件所列主体、日期与查询范围核实。查无记录仅适用于该次查询。' }}</p>
        <ReviewList v-slot="{rows}" :record="record" :kind="tab==='实际控制人' ? 'basic_identities' : 'basic_judicial'">
          <div v-for="f in rows" :key="f.id" class="dd-card-title">
            <div><strong>{{ f.label }}　{{ f.value || '待核实' }}</strong><p class="small muted">{{ f.options[0]?.file }} · {{ f.options[0]?.locator }}</p></div>
            <button class="text-button" @click="editing=f">{{ f.review==='未复核'?'核实依据':f.review }} →</button>
          </div>
        </ReviewList>
      </template>
      <details v-if="data.warnings.length || data.missing.length" class="dd-notice" open>
        <summary>待核实与补件</summary>
        <p v-for="m in [...data.warnings,...data.missing]" :key="m">{{ m }}</p>
      </details>
      <DecisionDialog v-if="editing" :item="editing" :save="save" :disabled="disabled" :record="record" @close="editing=undefined" />
    </template>
    <p v-else class="muted">请先识别基础材料。</p>
  </section>
</template>
<style scoped>
.ownership { display:flex; flex-wrap:wrap; justify-content:center; gap:12px; padding:18px; background:var(--selection); border-radius:10px; }
.branch { padding:10px 16px; background:var(--surface); border-radius:8px; border:1px solid var(--border); }
.branch strong,.company { color:var(--accent-ink); }
.company { flex:1 0 100%; border-top:1px solid var(--accent); padding-top:14px; text-align:center; font-weight:600; }
</style>
