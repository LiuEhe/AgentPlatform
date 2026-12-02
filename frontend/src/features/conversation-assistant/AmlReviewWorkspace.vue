<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Check, Download, FileSpreadsheet, FileText, LoaderCircle, ScanLine, X } from '@lucide/vue'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { useWordReportDownload } from '../../components/workbench/useWordReportDownload'
import { readAmlReview } from './amlReviewReport'
import type { FileView, MessageView } from './types'
import './aml-review.css'

const props = defineProps<{
  sessionId: string | null
  messages: MessageView[]
  files: FileView[]
  selectedIds: string[]
  loading?: boolean
  processing?: boolean
  uploading?: boolean
  controlsDisabled?: boolean
}>()
const emit = defineEmits<{ preview: [file: FileView]; remove: [id: string]; new: [] }>()
const review = computed(() => readAmlReview(props.messages, props.files, props.selectedIds, props.processing))
const stepNames = ['材料与范围', '研判与复核', '报告定稿']
const step = computed(() => review.value.phase === 'final' ? 2
  : review.value.phase === 'review' || review.value.phase === 'supplement' || props.processing ? 1 : 0)
const canEditFiles = computed(() => review.value.phase === 'intake' || review.value.phase === 'supplement')
const verdict = computed(() => {
  if (review.value.phase === 'final') return review.value.verdict || '已完成人工复核'
  return review.value.verdict || (review.value.phase === 'supplement' ? '请补充核验材料' : '')
})
const { isDownloading, downloadError, downloadWord } = useWordReportDownload(
  () => review.value.phase === 'final' ? review.value.reportMarkdown : '', '反洗钱审核定稿',
)
const metricAvailable = computed(() => review.value.metrics.some(item => item.value))
const expandedFindings = ref(false)
const visibleFindings = computed(() => expandedFindings.value ? review.value.findings : review.value.findings.slice(0, 3))
const viewport = ref<HTMLElement>()
const title = ref<HTMLElement>()
watch(() => [review.value.completionId, props.processing], async ([id, processing]) => {
  if (!id || processing || props.loading) return
  expandedFindings.value = false
  await nextTick()
  if (viewport.value) viewport.value.scrollTop = 0
  title.value?.focus({ preventScroll: true })
})
const plain = (value: string) => value.replace(/\\([\\#*_\x60[\]|])/g, '$1')
const html = (value: string) => DOMPurify.sanitize(
  marked.parse(value.replace(/（引用 [^）\r\n]+）/g, ''), { async: false }),
  { USE_PROFILES: { html: true }, FORBID_TAGS: ['img', 'form', 'video', 'audio'] },
)
function linkedFiles(ids: string[]) {
  return ids.flatMap(id => review.value.materials.filter(file => file.file_id === id))
}
</script>

<template>
  <section ref="viewport" class="aml-workbench" aria-labelledby="aml-workbench-title">
    <div class="aml-workbench-inner">
      <header class="aml-page-heading">
        <div class="aml-eyebrow"><ScanLine :size="17" aria-hidden="true" />反洗钱报告助手</div>
        <h1 id="aml-workbench-title" ref="title" tabindex="-1">反洗钱审核</h1>
        <p v-if="review.scope">{{ plain(review.scope) }}</p>
        <p v-else-if="!loading">上传合成交易流水和尽调表，填写客户姓名后发起审核。</p>
      </header>

      <ol class="aml-steps" aria-label="审核进度">
        <li v-for="(name, index) in stepNames" :key="name" :aria-current="index === step ? 'step' : undefined"
          :class="{ 'aml-step-done': index < step }">
          <span class="aml-step-number" aria-hidden="true"><Check v-if="index < step" :size="14" /><template v-else>{{ index + 1 }}</template></span>
          {{ name }}
        </li>
      </ol>

      <slot name="notices" />
      <div class="aml-workbench-grid">
        <div class="aml-workbench-stack">
          <section v-if="loading" class="aml-card" role="status">正在加载审核记录…</section>
          <section v-else-if="!sessionId" class="aml-card aml-start-card">
            <h2>新建反洗钱审核</h2>
            <p>准备一份 XLSX 流水和一份 PDF 或 DOCX 尽调表。</p>
            <button class="button button-primary" type="button" :disabled="controlsDisabled" @click="emit('new')">新建反洗钱审核</button>
          </section>

          <template v-else>
            <section v-if="verdict && !processing"
              class="aml-card aml-verdict" :class="{ 'aml-verdict-final': review.phase === 'final' }">
              <div class="aml-card-heading">
                <h2>{{ review.phase === 'final' ? '报告已定稿' : review.phase === 'review' ? 'AI 初步研判 · ' + verdict : verdict }}</h2>
                <span class="aml-status">{{ review.phase === 'final' ? '人工复核完成' : review.phase === 'review' ? '待人工复核' : '待补查' }}</span>
                <button v-if="review.phase === 'final'" class="button button-primary aml-download"
                  type="button" data-word-download :disabled="isDownloading" :aria-busy="isDownloading" @click="downloadWord">
                  <LoaderCircle v-if="isDownloading" :size="17" class="spin" aria-hidden="true" />
                  <Download v-else :size="17" aria-hidden="true" />
                  {{ isDownloading ? '正在生成 Word…' : '下载 Word' }}
                </button>
              </div>
              <p v-if="review.phase === 'review'">请结合交易证据和尽调材料完成复核。</p>
              <p v-else-if="review.phase === 'final'">审核结论 · {{ verdict }}</p>
              <p v-if="review.note && review.phase !== 'review'">复核意见 · {{ plain(review.note) }}</p>
              <p v-if="review.instructions">{{ review.instructions }}</p>
              <p v-if="downloadError" class="aml-download-error field-error" role="alert">{{ downloadError }} 可以重试下载。</p>
            </section>

            <p v-else-if="review.instructions && !processing" class="aml-card aml-notice" role="status">{{ review.instructions }}</p>

            <section v-if="metricAvailable && !processing" class="aml-card" aria-labelledby="aml-overview-title">
              <div class="aml-card-heading"><h2 id="aml-overview-title">交易概览</h2><span class="small muted">人民币元</span></div>
              <dl class="aml-metrics">
                <div v-for="item in review.metrics" :key="item.label"><dt>{{ item.label }}</dt><dd>{{ item.value ?? '待核' }}</dd></div>
              </dl>
            </section>

            <section v-if="review.findings.length && !processing" class="aml-card" aria-labelledby="aml-findings-title">
              <div class="aml-card-heading"><h2 id="aml-findings-title">研判依据</h2></div>
              <div id="aml-findings-list">
                <article v-for="(finding, index) in visibleFindings" :key="index" class="aml-finding">
                  <div>
                    <h3>{{ plain(finding.title) }}</h3>
                    <p v-for="reason in finding.reasons" :key="reason">{{ plain(reason) }}</p>
                  </div>
                  <div class="aml-finding-links">
                    <span class="small muted">{{ finding.label }}</span>
                    <button v-for="file in linkedFiles(finding.fileIds)" :key="file.file_id" class="text-button" type="button"
                      :aria-label="'查看证据 ' + file.original_name" @click="emit('preview', file)">
                      {{ file.original_name.toLowerCase().endsWith('.xlsx') ? '查看交易流水' : '查看尽调材料' }}
                    </button>
                  </div>
                </article>
              </div>
              <button v-if="review.findings.length > 3" class="text-button aml-findings-more"
                type="button" :aria-expanded="expandedFindings" aria-controls="aml-findings-list" @click="expandedFindings = !expandedFindings">
                {{ expandedFindings ? '收起研判依据' : '查看其余 ' + (review.findings.length - 3) + ' 条依据' }}
              </button>
            </section>

            <slot v-if="review.phase !== 'final' || processing" name="controls" />

            <div v-if="!processing && (review.extraSections.length || review.followup)" class="aml-card aml-details">
              <details v-if="review.followup" :open="review.phase === 'supplement'">
                <summary>待补材料与核查建议</summary>
                <div class="markdown-content" v-html="html(review.followup)"></div>
              </details>
              <details v-for="part in review.extraSections" :key="part.title">
                <summary>{{ part.title }}</summary>
                <div class="markdown-content" v-html="html(part.text)"></div>
              </details>
            </div>

          </template>
        </div>

        <aside class="aml-card aml-evidence" aria-labelledby="aml-evidence-title">
          <div class="aml-card-heading"><h2 id="aml-evidence-title">材料证据</h2><span class="small muted">{{ review.materials.length }} 份材料</span></div>
          <ul v-if="review.materials.length" class="aml-evidence-list">
            <li v-for="file in review.materials" :key="file.file_id">
              <button class="aml-file-open" type="button" :aria-label="'预览' + file.original_name" @click="emit('preview', file)">
                <span class="aml-file-icon">
                  <FileSpreadsheet v-if="file.original_name.toLowerCase().endsWith('.xlsx')" :size="18" aria-hidden="true" />
                  <FileText v-else :size="18" aria-hidden="true" />
                </span>
                <span class="aml-file-name" :title="file.original_name">{{ file.original_name }}</span>
              </button>
              <button v-if="canEditFiles && selectedIds.includes(file.file_id)" class="icon-button" type="button"
                :disabled="controlsDisabled || processing" :aria-label="'移除' + file.original_name" @click="emit('remove', file.file_id)"><X :size="16" aria-hidden="true" /></button>
            </li>
          </ul>
          <p v-else-if="!uploading" class="small muted">{{ step === 0 ? '本轮尚未选择材料。' : '未找到本轮关联的材料。' }}</p>
          <p v-if="uploading" class="working" role="status"><LoaderCircle class="spin" :size="16" aria-hidden="true" />正在读取材料…</p>
        </aside>
      </div>
    </div>
  </section>
</template>
