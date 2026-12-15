<script setup lang="ts">
import { computed, ref } from 'vue'
import { renderMarkdown } from '../../../shared/components/markdown'
import { fieldLabel, loans, type CaseView, type ReportKind } from './types'

const props = defineProps<{ record: CaseView; disabled: boolean; busy: boolean }>()
const emit = defineEmits<{ generate: [kind: ReportKind] }>()
const preference = ref<ReportKind>()
const kind = computed<ReportKind>(() => props.record.formal_ready && preference.value !== 'draft' ? 'formal' : 'draft')
const ready = computed(() => kind.value === 'formal' ? props.record.formal_ready : props.record.draft_ready)

function literal(text: string) {
  return text.replace(/\s+/g, ' ').trim().replace(/[&<>"'\\`*_[\]()#:!|~]/g, char => `&#${char.charCodeAt(0)};`)
}

const html = computed(() => {
  const record = props.record
  const fields = Object.entries(record.fields).flatMap(([key, field]) => {
    const manual = field.source === 'manual' && !field.evidence_ids.length
    if (!field.confirmed || !field.value || field.source === 'conflict' || (manual && kind.value === 'formal')) return []
    return [`- **${literal(fieldLabel(key))}** ${literal(field.value)}${manual ? '（手工填写，待补证据）' : ''}`]
  })
  const markdown = [
    '### 申请概况',
    `- **客户名称** ${literal(record.company_name)}`,
    `- **建档申请金额** ${literal(record.amount_wan)} 万元`,
    `- **贷款类型** ${loans[0]}`,
  ]
  if (fields.length) markdown.push('', '### 调查信息', ...fields)
  for (const ch of record.analysis?.chapters ?? []) {
    if (kind.value === 'draft' || ch.confirmed) markdown.push('', '### ' + literal(ch.key), literal(ch.base + ch.text))
  }
  return renderMarkdown(markdown.join('\n'), { FORBID_TAGS: ['a', 'img', 'audio', 'video', 'iframe'] })
})
const pending = computed(() => {
  const files = new Map(props.record.materials.map(material => [material.id, material.file_name]))
  return [...new Set(props.record.issues.filter(issue => issue.blocking !== false).map(issue => {
    const file = issue.material_id && files.get(issue.material_id)
    return file ? `${file} · ${issue.message}` : issue.message
  }))]
})
</script>

<template>
  <section class="dd-card" aria-label="报告预览">
    <div class="dd-card-title">
      <h2>授信尽调报告预览</h2>
      <div class="dd-actions">
        <div v-if="record.draft_ready && record.formal_ready" class="dd-actions" role="group" aria-label="报告类型">
          <button class="button" type="button" :aria-pressed="kind === 'draft'" @click="preference = 'draft'">草稿</button>
          <button class="button" type="button" :aria-pressed="kind === 'formal'" @click="preference = 'formal'">正式报告</button>
        </div>
        <span v-else class="dd-status">草稿</span>
        <button class="button button-primary" type="button" :disabled="disabled || !ready" @click="emit('generate', kind)">
          {{ busy ? '正在生成 Word…' : '生成 Word 报告' }}
        </button>
      </div>
    </div>
    <p v-if="record.analysis" class="muted small">已确认 {{ record.analysis.chapters.filter(ch => ch.confirmed).length }} / {{ record.analysis.chapters.length }} 章 · 正式报告仅采用已确认章节，风险提示始终保留。</p>
    <section v-for="q in record.analysis?.questions.filter(item => item.title === '征信及司法风险')" :key="q.key" class="dd-notice">
      <strong>风险披露 · {{ q.status }}</strong><p>{{ q.reason }} {{ q.text }}</p>
    </section>
    <template v-if="!record.analysis">
      <p v-for="(issue, index) in record.issues.filter(row => row.code === 'CREDIT_RISK')" :key="index" class="dd-notice">风险披露 · 尚待调查人核实　{{ issue.message }}</p>
    </template>
    <article class="markdown-content dd-report-body" aria-label="报告正文预览" v-html="html"></article>
    <section v-if="kind === 'draft' && pending.length" class="markdown-content" aria-label="正式报告待处理事项">
      <h3>正式报告待处理事项</h3>
      <ul><li v-for="issue in pending" :key="issue">{{ issue }}</li></ul>
    </section>
  </section>
</template>
