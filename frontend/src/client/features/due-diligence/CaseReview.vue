<script setup lang="ts">
import { computed, ref } from 'vue'
import BasicPanel from './basic-diligence/BasicPanel.vue'
import CrossValidationPanel from './cross-validation/CrossValidationPanel.vue'
import CreditPanel from './credit-report/CreditPanel.vue'
import CreditNotice from './credit-report/CreditNotice.vue'
import FinancePanel from './finance/FinancePanel.vue'
import FinanceNotice from './finance/FinanceNotice.vue'
import ReviewTabs from './ReviewTabs.vue'
import type { SaveReview } from './types'
import TaxPanel from './tax/TaxPanel.vue'
import BusinessPanel from './business/BusinessPanel.vue'
import BusinessNotice from './business/BusinessNotice.vue'
import BankPanel from './bank-flow/BankPanel.vue'
import BankNotice from './bank-flow/BankNotice.vue'
import TaxNotice from './tax/TaxNotice.vue'
import DraftBlocks from './DraftBlocks.vue'
import type { CaseView, Changes } from './types'

const props = defineProps<{ record: CaseView; pending: Changes; disabled: boolean; saveReview: SaveReview }>()
const emit = defineEmits<{ change: [key: string, value: string | null]; photo: [key: string, file: File]; next: []; materials: [] }>()
const active = ref('')
const tab = ref('报告草稿')
const body = ref<HTMLElement>()
const chapterRows = [1, 4, 32, 45, 66, 75, 77, 80, 83]
const draft = computed(() => props.record.draft)
const form = computed(() => {
  const d = draft.value
  const values = { ...d.values }
  if(d.supplements?.length) values['风险分析']=d.manual['风险分析']??d.automatic['风险分析']??''
  const manual = new Set(Object.keys(d.manual))
  for (const [key, value] of Object.entries(props.pending)) {
    if (value === null) { manual.delete(key); values[key] = d.automatic[key] ?? '' }
    else { manual.add(key); values[key] = value }
  }
  return {
    id: props.record.id, values, manual, disabled: props.disabled, locked: new Set(d.needs_scope),
    focus: (key: string) => { active.value = key },
    change: (key: string, value: string) => { active.value = key; emit('change', key, value) },
    photo: (key: string, file: File) => emit('photo', key, file),
  }
})
const sources = computed(() => props.record.evidence.filter(e => draft.value.references[active.value]?.includes(e.evidence_id)))
const conflicts = computed(() => [...form.value.manual].filter(k => k in draft.value.automatic && form.value.values[k] !== draft.value.automatic[k]))
const unresolved = computed(() => Object.entries(draft.value.conflicts).filter(([k]) => !form.value.manual.has(k)))
const stale = computed(() => Object.keys(draft.value.stale).filter(k => !form.value.manual.has(k)))
function jump(index: number) {
  body.value?.querySelector(`:scope > table > tbody > tr[data-row="${chapterRows[index]}"]`)?.scrollIntoView({ block: 'start' })
}
</script>
<template>
  <section class="dd-stack" aria-label="草稿复核">
    <ReviewTabs v-model="tab" label="复核内容" :items="['报告草稿', '基础尽调', '财务概览', '税务分析', '流水分析', '经营分析','征信分析','交叉校验']" />
    <BasicPanel v-if="tab==='基础尽调'" :record="record" :disabled="disabled" :save="saveReview" @materials="emit('materials')" @jump="tab=$event" />
    <CrossValidationPanel v-if="record.modules?.cross_validation" v-show="tab==='交叉校验'" :key="record.id" :active="tab==='交叉校验'" :record="record" :summary="record.modules.cross_validation" :disabled="disabled" :save="saveReview" @jump="tab=$event" @materials="emit('materials')" />
    <p v-else-if="tab==='交叉校验'" class="dd-notice">请先识别材料，再进行交叉校验。<button class="text-button" @click="emit('materials')">返回材料</button></p>
    <CreditPanel v-if="tab==='征信分析'" :key="record.id" :record="record" :data="record.modules?.credit_report ?? {subjects:[],policy:{},slots:{},risk_counts:{},authorizations:[],notes:[],sections:[]}" :disabled="disabled" :save="saveReview" @materials="emit('materials')" />
    <BusinessPanel @validate="tab='交叉校验'" v-if="tab === '经营分析' && record.modules?.business" :record="record" :summary="record.modules.business" :save="saveReview" :disabled="disabled" @materials="emit('materials')" />
    <BankPanel v-if="tab === '流水分析' && record.modules?.bank_flow" :flow="record.modules.bank_flow" :record="record" :save="saveReview" :disabled="disabled" @materials="emit('materials')" />
    <TaxPanel v-if="tab === '税务分析' && record.modules?.tax" :key="record.revision" :record="record" :saved="record.modules.tax" :save="saveReview" :disabled="disabled" @materials="emit('materials')" />
    <FinancePanel v-show="tab === '财务概览'" :record="record" :save="saveReview" :disabled="disabled" @materials="emit('materials')" />
    <div v-show="tab === '报告草稿'" class="dd-stack">
    <div v-if="record.modules?.basic_diligence?.conflicts || record.modules?.cross_validation?.warnings.length" class="dd-notice dd-row">
      <button v-if="record.modules.basic_diligence?.conflicts" class="text-button" @click="tab='基础尽调'">基础档案有 {{ record.modules.basic_diligence.conflicts }} 项冲突</button>
      <button v-if="record.modules.cross_validation?.warnings.length" class="text-button" @click="tab='交叉校验'">交叉校验依据已变化，请重新核实</button>
    </div>
    <CreditNotice :record="record" @review="tab='征信分析'" />
    <FinanceNotice :record="record" @review="tab = '财务概览'" />
    <BusinessNotice :record="record" @review="tab = '经营分析'" />
    <BankNotice :record="record" @review="tab = '流水分析'" />
    <TaxNotice :record="record" @review="tab = '税务分析'" />
    <p v-if="draft.model_error" class="dd-notice">AI 分析未完成，已保留可用内容。可点击「更新 AI 分析」重试。</p>
    <details v-if="stale.length" class="dd-notice">
      <summary>数据已变化，{{ stale.length }} 处 AI 分析待更新。下载时仅使用已更新的内容。</summary>
      <p v-for="key in stale" :key="key">{{ key }} · 更新前的内容　{{ draft.stale[key] }}</p>
    </details>
    <details v-if="unresolved.length" class="dd-notice">
      <summary>{{ unresolved.length }} 个位置存在不同的材料记录，已留空，请对照原件填写。</summary>
      <p v-for="[key, options] in unresolved" :key="key">{{ key }} · {{ options.join(' 或 ') }}</p>
    </details>
    <details v-if="conflicts.length" class="dd-notice">
      <summary>已保留 {{ conflicts.length }} 项与自动填写不同的人工修改</summary>
      <div v-for="key in conflicts" :key="key" class="dd-row">
        {{ key }} · 人工值 {{ form.values[key] || '（已清空）' }} · 自动值 {{ draft.automatic[key] }}
        <button class="text-button" :disabled="disabled" @click="emit('change', key, null)">采用自动值</button>
      </div>
    </details>
    <div v-show="active" class="dd-field-source">
      <span>{{ active }} · {{ form.manual.has(active) ? '人工填写' : draft.origins[active] || '未填写' }}</span>
      <button v-if="form.manual.has(active)" class="text-button" :disabled="disabled" @click="emit('change', active, null)">恢复自动填写</button>
      <details v-if="sources.length" :key="active">
        <summary>查看依据（{{ sources.length }}）</summary>
        <p v-for="e in sources" :key="e.evidence_id">{{ e.file_name }} · {{ e.locator }}　{{ e.text }}</p>
      </details>
    </div>
    <article class="dd-bank">
      <div class="dd-bank-cover">
        <h2>{{ record.layout.cover[3]?.[0] && 'text' in record.layout.cover[3][0] ? record.layout.cover[3][0].text : '' }}</h2>
        <div class="dd-bank-note"><DraftBlocks :blocks="[{ parts: record.layout.cover[5]! }]" :form="form" /></div>
        <DraftBlocks :blocks="record.layout.cover.slice(7, 20).filter(parts => parts.length).map(parts => ({ parts }))" :form="form" />
      </div>
      <div class="dd-bank-directory">
        <DraftBlocks :blocks="[{ parts: record.layout.cover[21]! }]" :form="form" />
        <button v-for="(parts, i) in record.layout.cover.slice(23, 32)" :key="i" @click="jump(i)">
          {{ '一二三四五六七八九'[i] }}、{{ parts[0] && 'text' in parts[0] ? parts[0].text : '' }}
        </button>
        <DraftBlocks :blocks="record.layout.cover.slice(35, 45).filter(parts => parts.length).map(parts => ({ parts }))" :form="form" />
      </div>
      <div ref="body" class="dd-bank-scroll">
        <DraftBlocks :blocks="[{ table: record.layout.table }]" :form="form" />
      </div>
    </article>
    <div class="dd-actions"><button class="button button-primary" @click="emit('next')">前往报告下载 →</button></div>
    </div>
  </section>
</template>
