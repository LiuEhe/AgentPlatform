<script setup lang="ts">
import { computed } from 'vue'
import type { CaseView } from '../types'
const props=defineProps<{record:CaseView; preview?:boolean}>()
defineEmits<{review:[]}>()
const data=computed(()=>props.record.modules?.credit_report)
</script>
<template>
  <section v-if="data?.subjects.length" class="dd-notice">
    <strong>征信复核 · {{ data.subjects.length }} 个主体 · 高风险待复核 {{ data.risk_counts.high || 0 }} 项 · 中风险待复核 {{ data.risk_counts.medium || 0 }} 项</strong>
    <p v-for="note in data.notes" :key="note">{{ note }}</p>
    <p v-for="entry in data.sections" :key="entry">{{ entry }}</p>
    <button class="text-button" @click="$emit('review')">{{ preview?'返回草稿复核':'查看征信分析' }} →</button>
  </section>
</template>
