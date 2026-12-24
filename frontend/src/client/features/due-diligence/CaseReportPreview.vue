<script setup lang="ts">
import CreditNotice from './credit-report/CreditNotice.vue'
import FinanceNotice from './finance/FinanceNotice.vue'
import TaxNotice from './tax/TaxNotice.vue'
import BusinessNotice from './business/BusinessNotice.vue'
import BankNotice from './bank-flow/BankNotice.vue'
import { Download } from '@lucide/vue'
import type { CaseView } from './types'
defineProps<{ record: CaseView; disabled: boolean; downloading: boolean; error: string }>()
defineEmits<{ review: []; download: [] }>()
</script>
<template>
  <section class="dd-card">
    <div class="dd-card-title">
      <div>
        <h2>流动资金贷款调查报告</h2>
        <p class="muted">{{ record.company_name }} · Word 文档</p>
        <p class="small muted">包含封面、目录、声明和九章正文，未填写的位置保留空白。</p>
      </div>
      <div class="dd-actions">
        <button class="button" @click="$emit('review')">返回草稿复核</button>
        <button class="button button-primary" :disabled="disabled" @click="$emit('download')">
          <Download :size="16" />{{ downloading ? '正在生成…' : '下载报告' }}</button>
      </div>
    </div>
    <CreditNotice :record="record" preview @review="$emit('review')" />
    <FinanceNotice :record="record" preview @review="$emit('review')" />
    <BusinessNotice :record="record" preview @review="$emit('review')" />
    <BankNotice :record="record" preview @review="$emit('review')" />
    <TaxNotice :record="record" preview @review="$emit('review')" />
    <p v-if="Object.keys(record.draft.stale).some(k => !(k in record.draft.manual))" class="inline-note">数据已变化，旧 AI 段落不会写入报告。</p>
    <p v-if="error" class="field-error" role="alert">{{ error }}</p>
  </section>
</template>
