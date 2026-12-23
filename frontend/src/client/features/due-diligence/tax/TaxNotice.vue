<script setup lang="ts">
import { computed } from 'vue'
import type { CaseView } from '../types'
import { money } from './types'
const props = defineProps<{ record: CaseView; preview?: boolean }>()
defineEmits<{ review: [] }>()
const tax = computed(() => props.record.modules?.tax)
</script>
<template>
  <div v-if="tax && (tax.status !== 'empty' || tax.manual_stale)" class="dd-notice">
    <strong>上年纳税额 · </strong>
    <span v-if="'上年纳税额' in record.draft.manual">人工填写 {{ record.draft.manual['上年纳税额'] || '（留空）' }}{{ tax.manual_stale ? '，统计依据已变化，请复核' : '' }}</span>
    <span v-else-if="tax.adopted">{{ money(tax.amount) }} 元{{ tax.missing.length ? '（按现有资料确认）' : '' }}</span>
    <span v-else>尚未自动填入，请核对主体及完税资料。</span>
    <p>{{ tax.selection.year }} 年 · {{ tax.label }} · {{ tax.selected_names.join('、') || '主体待选' }} · {{ tax.selection.tax_kinds.join('、') || '税种待选' }}</p>
    <details v-if="tax.missing.length"><summary>查看 {{ tax.missing.length }} 项核对提示</summary>
      <p v-for="message in tax.missing" :key="message">{{ message }}</p>
    </details>
    <button class="text-button" @click="$emit('review')">{{ preview ? '返回复核' : '查看税务分析' }} →</button>
  </div>
</template>
