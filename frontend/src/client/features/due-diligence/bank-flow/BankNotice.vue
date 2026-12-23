<script setup lang="ts">
import { computed } from 'vue'
import type { CaseView } from '../types'
const props = defineProps<{ record: CaseView; preview?: boolean }>()
defineEmits<{ review: [] }>()
const flow = computed(() => props.record.modules?.bank_flow)
</script>
<template>
  <div v-if="flow && (flow.accounts.length || flow.warning_count || flow.stale.length)" class="dd-notice">
    <strong>银行流水 · 已选 {{ flow.accounts.filter(a => a.selected).length }} 户 · {{ flow.pending }} 笔待确认</strong>
    <p v-if="flow.stale.length">流水依据已变化，请核对人工填写的{{ flow.stale.join('、') }}。</p>
    <p v-if="!flow.report['is_已提供银行流水']">近 12 个月的覆盖范围尚未核实，未自动勾选已提供流水。</p>
    <p v-if="flow.warning_count || flow.risk_count">有 {{ flow.warning_count }} 项材料提示，{{ flow.risk_count }} 笔流水需核对。</p>
    <button class="text-button" @click="$emit('review')">{{ preview ? '返回草稿复核' : '查看流水分析' }} →</button>
  </div>
</template>
