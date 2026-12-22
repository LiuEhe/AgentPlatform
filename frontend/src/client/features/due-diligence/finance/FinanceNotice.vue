<script setup lang="ts">
import { computed } from 'vue'
import type { CaseView } from '../types'
import { scopeName } from './types'
const props = defineProps<{ record: CaseView; preview?: boolean }>()
defineEmits<{ review: [] }>()
const finance = computed(() => props.record.modules?.finance)
const scope = computed(() => finance.value?.scopes[finance.value.report_scope ?? ''])
</script>
<template>
  <div v-if="finance && finance.status !== 'empty'" class="dd-notice">
    <div class="dd-card-title">
      <strong>{{ finance.report_scope ? '报告采用 · ' + scopeName(finance.report_scope, Object.keys(finance.scopes)) : '尚未采用报表口径，报告仅填入可用内容' }}</strong>
      <button v-if="!preview" class="text-button" @click="$emit('review')">查看财务概览 →</button>
    </div>
    <details v-if="Object.keys(finance.unbound_edits ?? {}).length">
      <summary>以下手填值没有报表口径，已保留供核对，未填入当前报表。</summary>
      <p v-for="(value, slot) in finance.unbound_edits" :key="slot">{{ slot }} · {{ value || '已清空' }}</p>
    </details>
    <p v-for="message in finance.warnings" :key="message">{{ message }}</p>
    <p v-if="scope?.missing.length">待补充 · {{ scope.missing.join('、') }}</p>
    <details v-if="scope?.risks.length">
      <summary>有 {{ scope.risks.length }} 项风险提示{{ '风险分析' in record.draft.manual ? '，风险栏已人工修改，请确认以下内容已披露' : '' }}</summary>
      <p v-for="(risk, i) in scope.risks" :key="i">{{ risk.period }} {{ risk.message }}</p>
    </details>
  </div>
</template>
