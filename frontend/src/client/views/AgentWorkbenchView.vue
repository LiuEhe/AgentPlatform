<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { CircleQuestionMark, Network, ShieldCheck, Square } from '@lucide/vue'
import { ApiError } from '../../shared/http/client'
import { submitReview } from '../api/reviews'
import ExecutionStatus from '../components/workbench/ExecutionStatus.vue'
import ConfirmDialog from '../../shared/components/ConfirmDialog.vue'
import { useAgentAvailability } from '../features/agent-directory/useAgentAvailability'
import ReviewReport from '../features/institution-review/ReviewReport.vue'
import ReviewUpload from '../features/institution-review/ReviewUpload.vue'
import type { ReviewSource, ReviewStatus, ReviewSubmission } from '../features/institution-review/types'

const route = useRoute()
const agentId = computed(() => String(route.params.agentId ?? ''))
const isKnownAgent = computed(() => agentId.value === 'institution-review')
const { disabled: agentDisabled, checking, refresh } = useAgentAvailability(() => isKnownAgent.value ? 'institution_review' : null)
const status = ref<ReviewStatus>('idle')
const statusMessage = ref('')
const report = ref('')
const source = ref<ReviewSource>()
const stopped = ref(false)
const stopOpen = ref(false)
let controller: AbortController | null = null
function reset() {
  controller?.abort(); controller = null
  stopOpen.value = false
  status.value = 'idle'; statusMessage.value = ''; report.value = ''; stopped.value = false
}
watch(agentId, reset)
onBeforeUnmount(() => { controller?.abort() })
async function runReview(submission: ReviewSubmission) {
  if (agentDisabled.value || status.value === 'submitting') return
  stopOpen.value = false
  const request = new AbortController()
  controller = request
  status.value = 'submitting'; stopped.value = false
  statusMessage.value = '正在核对条款与相关依据，完成后会显示完整报告。'
  report.value = ''
  source.value = { draft: submission.file.name, mode: submission.mode,
    ...(submission.mode === 'standard_document' ? { standard: submission.standardFile.name } : {}) }
  try {
    const markdown = await submitReview(submission, request.signal)
    if (request.signal.aborted || controller !== request) return
    report.value = markdown
    status.value = 'success'; statusMessage.value = '审核完成'
  } catch (error) {
    if (request.signal.aborted || controller !== request) return
    status.value = 'error'
    statusMessage.value = error instanceof ApiError ? error.message : '审核未能完成，请稍后重试。'
    if (error instanceof ApiError && error.code === 'AGENT_DISABLED') void refresh()
  } finally {
    if (controller === request) { controller = null; stopOpen.value = false }
  }
}
function stopWaiting() {
  if (status.value !== 'submitting') { stopOpen.value = false; return }
  controller?.abort(); controller = null
  status.value = 'idle'; stopped.value = true
  stopOpen.value = false
}
function revise() { report.value = ''; status.value = 'idle'; statusMessage.value = '' }
</script>

<template>
  <section v-if="!isKnownAgent" class="not-found-panel">
    <CircleQuestionMark :size="42" aria-hidden="true" /><h1>暂时找不到这位智能体</h1><p>回到目录，看看当前的智能体。</p><RouterLink class="button button-primary" to="/agents">返回智能体目录</RouterLink>
  </section>
  <section v-else class="workbench-page">
    <template v-if="!report">
      <div class="page-title"><div><div class="eyebrow"><ShieldCheck :size="20" aria-hidden="true" />制度审核</div><h1>从一份草稿，开始审核。</h1><p>选择审核依据，材料准备好后再开始。</p></div><RouterLink class="button" :to="`/agents/${agentId}/flow`"><Network :size="18" aria-hidden="true" />查看审核流程</RouterLink></div>
    </template>
    <p v-if="agentDisabled" class="inline-note" role="status">
      制度审核已停用。已有报告仍可下载。
      <button class="text-button" type="button" :disabled="checking" @click="refresh">刷新状态</button>
    </p>
    <ReviewUpload v-show="!report" :disabled="status === 'submitting'" :unavailable="agentDisabled" @submit="runReview" />
    <div v-if="status === 'submitting'" class="review-waiting">
      <ExecutionStatus :status="status" :message="statusMessage" />
      <div class="row between"><span class="muted small">停止等待不会撤回已提交的审核。</span><button class="button button-danger" type="button" @click="stopOpen = true"><Square :size="16" aria-hidden="true" />停止等待</button></div>
    </div>
    <ExecutionStatus v-else-if="status === 'error'" :status="status" :message="statusMessage" />
    <p v-if="stopped" class="inline-note" role="status">已停止等待。材料仍在当前页面，已提交的审核可能继续执行；重新提交会从头开始。</p>
    <ReviewReport v-if="report" :markdown="report" :source="source" @restart="revise" />
    <ConfirmDialog id="stop-review" v-model:open="stopOpen" title="停止等待报告？" cancel-label="继续等待" confirm-label="停止等待" variant="danger" @confirm="stopWaiting">
      <p>停止等待不会撤回已提交的审核。若重新提交，将从头开始。</p>
    </ConfirmDialog>
  </section>
</template>
