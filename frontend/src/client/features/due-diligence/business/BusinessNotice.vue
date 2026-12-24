<script setup lang="ts">
import { computed } from 'vue'
import type { CaseView } from '../types'
const props = defineProps<{ record: CaseView; preview?: boolean }>()
defineEmits<{ review: [] }>()
const data = computed(() => props.record.modules?.business)
</script>
<template>
  <div v-if="data && (data.contract_count || data.invoice_count || data.invalid || data.stale.length || data.warning_count)" class="dd-notice">
    <strong>经营核验 · {{ data.matched }} 份合同可比对票款 · {{ data.unassigned }} 笔未分配完毕</strong>
    <p v-if="data.invalid">{{ data.invalid }} 组分配已失效，已从合同进度中移除。</p>
    <p v-if="data.stale.length">经营依据变化，请复核人工填写的{{ data.stale.join('、') }}。</p>
    <button class="text-button" @click="$emit('review')">{{ preview ? '返回复核' : '查看经营分析' }}</button>
  </div>
</template>
