<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowLeft, FolderOpen, Menu, Plus, Square, Trash2 } from '@lucide/vue'
import ThemeSwitcher from '../../../shared/components/ThemeSwitcher.vue'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import PlatformBrand from '../../../shared/components/PlatformBrand.vue'
import AccountMenu from '../../../shared/identity/AccountMenu.vue'
import { useAgentAvailability } from '../agent-directory/useAgentAvailability'
import ModelSelector from '../../components/workbench/ModelSelector.vue'
import WorkbenchSteps from '../../components/workbench/WorkbenchSteps.vue'
import CaseIntake from './CaseIntake.vue'
import CaseMaterials from './CaseMaterials.vue'
import CaseReportPreview from './CaseReportPreview.vue'
import CaseReview from './CaseReview.vue'
import { useCases } from './useCases'
import { useCaseDownload } from './useCaseDownload'
import * as api from './api'
import { phases, isMaterialImage, materialError, type Intake, type Changes, type CaseView } from './types'
import './workbench.css'

defineOptions({ name: 'DueDiligenceWorkbench' })
const availability = useAgentAvailability(() => 'due_diligence')
const { cases, current, next, modelId, busy, loading, stale, error, progress, disconnected, failed, writable, deletions,
  loadList, select: loadCase, refresh, newCase, save, update, upload, retryUpload, run, cancel, patch, reconnect } = useCases(() => availability.disabled.value)
const { deleting, pendingDeletions, deletionError, deleteSession, retryDeletion } = deletions
const { download, downloading, downloadError } = useCaseDownload(() => current.value?.id)

const steps = ['建档与材料', '材料识别', '草稿复核', '报告下载']
const step = ref(0)
const mobileList = ref(false)
const viewport = ref<HTMLElement>()
const heading = ref<HTMLElement>()
const confirmation = ref<CaseView>()
const pending = ref<Changes>({})
const dirty = computed(() => !!Object.keys(pending.value).length)
const saving = ref(false)
let timer: ReturnType<typeof setTimeout>
let flight: Promise<boolean> | undefined
const canStart = computed(() => current.value?.materials.some(m => m.included))
const runProgress = computed(() => {
  const match = /^已处理 (\d+)\/(\d+) 份材料/.exec(progress.value)
  if (!match || !current.value?.active_run_id) return undefined
  const done = Number(match[1]), total = Number(match[2])
  return total > 0 && done <= total ? { done, total } : undefined
})


watch(() => current.value?.id, id => {
  clearTimeout(timer)
  pending.value = {}
  mobileList.value = false
  confirmation.value = undefined
  step.value = id ? 1 : 0
  if (viewport.value) viewport.value.scrollTop = 0
}, { flush: 'sync' })
onDeactivated(() => { clearTimeout(timer); confirmation.value = undefined; mobileList.value = false })
onBeforeUnmount(() => clearTimeout(timer))

function change(key: string, value: string | null) {
  pending.value[key] = value
  clearTimeout(timer)
  timer = setTimeout(() => void flush(), 650)
}
async function savePending() {
  const id = current.value?.id
  saving.value = true
  try {
    while (dirty.value) {
      const changes = { ...pending.value }
      if (!await patch(changes) || current.value?.id !== id) return false
      for (const [key, value] of Object.entries(changes)) {
        if (pending.value[key] === value) delete pending.value[key]
      }
    }
    return true
  } finally { saving.value = false }
}
async function flush() {
  clearTimeout(timer)
  if (flight) return flight
  if (!dirty.value) return true
  flight = savePending().finally(() => { flight = undefined })
  return flight
}
async function saveFinance(payload: import('./finance/types').FinancePatch) {
  const id = current.value?.id
  if (!await flush() || !id || id !== current.value?.id) return false
  return patch({}, payload)
}
async function go(index: number) {
  if (step.value === index || !await flush()) return
  step.value = index
  await nextTick()
  if (viewport.value) viewport.value.scrollTop = 0
  heading.value?.focus({ preventScroll: true })
}
async function select(id: string) {
  if (await flush()) await loadCase(id)
}
async function selectNew() {
  if (!await flush()) return
  mobileList.value = false
  newCase()
  step.value = 0
}
async function saveIntake(intake: Intake, files: File[]) {
  const c = current.value
  const changed = !c || (Object.keys(intake) as (keyof Intake)[]).some(k => c[k] !== intake[k])
  if (changed && !await save(intake)) return false
  if (files.length) await upload(files)
  return true
}
async function photo(key: string, file: File) {
  if (!await flush()) return
  const problem = materialError(file)
  if (problem || !isMaterialImage(file.name.split('.').pop() ?? '')) { error.value = '请选择不超过 32 MiB 的 JPG、JPEG 或 PNG 照片。'; return }
  let id = ''
  if (await update(async (c, signal) => {
    id = (await api.uploadMaterial(c.id, file, undefined, signal, 'M51')).id
  })) {
    change(key, id)
    await flush()
  }
}
async function analyze() {
  if (await flush()) await run('analyze')
}
async function getReport() {
  if (!await flush()) return
  const c = current.value
  if (c) await download(c.company_name + '-流动资金贷款调查报告.docx', signal => api.downloadReport(c, signal))
}
async function confirm() {
  const c = confirmation.value
  confirmation.value = undefined
  if (c && cases.value.some(item => item.id === c.id && !item.active_run_id)) await deleteSession(c.id)
}
</script>
<template>
  <section class="conversation-page dd-workspace" :class="{ 'dd-list-open': mobileList }">
    <aside class="dd-sidebar" aria-label="案件列表">
      <PlatformBrand />
      <div class="dd-card-title"><h2>案件列表</h2><button type="button" class="dd-mobile text-button" @click="mobileList = false">返回案件</button></div>
      <button class="button" type="button" :disabled="busy || loading || deleting || availability.disabled.value" @click="selectNew"><Plus :size="16" aria-hidden="true" /> 新建案件</button>
      <nav class="dd-cases" aria-label="选择案件">
        <div v-for="c in cases" :key="c.id" class="dd-case-row" :class="{ active: c.id === current?.id }">
          <button :data-case-id="c.id" class="dd-case-select" type="button" :disabled="busy || deleting"
            :aria-current="c.id === current?.id ? 'page' : undefined" @click="select(c.id)">
            <strong>{{ c.company_name }}</strong><span>{{ phases[c.phase] }}</span></button>
          <button class="icon-button history-delete" type="button" :disabled="busy || loading || deleting || c.phase === 'processing'"
            :aria-label="`删除案件：${c.company_name}`" @click="confirmation = c"><Trash2 :size="16" aria-hidden="true" /></button>
        </div>
        <p v-if="!cases.length && !loading" class="muted small">暂无案件。</p>
      </nav>
      <button v-if="next" class="text-button" :disabled="busy || loading" @click="loadList(true)">加载更多案件</button>
    </aside>
    <div class="dd-main">
      <header class="conversation-header">
        <div class="row"><button class="icon-button dd-mobile" aria-label="打开案件列表" @click="mobileList = true"><Menu :size="18" /></button>
          <RouterLink class="back-link" to="/agents"><ArrowLeft :size="16" aria-hidden="true" /> 智能体</RouterLink><span>/</span><span>授信尽调</span></div>
        <div class="header-actions"><ThemeSwitcher /><AccountMenu /></div>
      </header>
      <div class="dd-progress-header">
        <WorkbenchSteps :steps="steps" :current="step" :navigate="go" label="尽调进度" />
      </div>
      <div v-if="current?.active_run_id || progress" class="dd-run-region">
        <div class="dd-notice dd-run-notice">
          <div class="dd-run-progress">
            <span role="status">{{ runProgress ? `本轮${progress}` : progress || '正在处理材料…' }}</span>
            <div v-if="current?.active_run_id" class="dd-run-track" :class="{ 'dd-run-track-pending': !runProgress }" role="progressbar"
              aria-label="材料识别进度" :aria-valuenow="runProgress?.done" :aria-valuemax="runProgress?.total">
              <span :style="runProgress ? { width: `${100 * runProgress.done / runProgress.total}%` } : undefined"></span>
            </div>
          </div>
          <div v-if="current?.active_run_id" class="dd-actions">
            <button v-if="disconnected" class="button" type="button" :disabled="busy || loading" @click="reconnect">重连任务</button>
            <button class="button" type="button" :disabled="busy || loading" @click="cancel">
              <Square :size="16" aria-hidden="true" />停止任务
            </button>
          </div>
        </div>
      </div>
      <div ref="viewport" class="dd-content">
        <header class="dd-heading"><div><p v-if="current" class="dd-phase"><FolderOpen :size="16" aria-hidden="true" /> {{ steps[step] }}</p>
          <h1 ref="heading" tabindex="-1">{{ current?.company_name || (step ? steps[step] : '新建授信尽调案件') }}</h1>
          <p v-if="current" class="muted">{{ current.loan_type }} · {{ current.amount_wan }} 万元 · {{ current.customer_manager }}</p>
          <p v-else-if="!current && !loading && !step" class="muted">填写申请方案并添加调查材料，核对草稿字段后生成授信报告。</p></div>
          <div v-if="current && (step === 1 || step === 2)" class="dd-actions">
            <template v-if="step === 2">
              <span role="status" class="small muted">{{ saving ? '正在保存…' : dirty ? '有未保存修改' : '草稿已保存' }}</span>
              <button v-if="dirty && !saving" class="button" :disabled="!writable" @click="flush">保存草稿</button>
            </template>
            <ModelSelector v-model="modelId" placement="bottom-start" :disabled="!writable" />
            <button v-if="step === 1" class="button" :disabled="!canStart || !writable" @click="run('recognize')">
              {{ current.has_assessment ? '重新识别' : '开始识别' }}</button>
            <button v-else class="button" :disabled="!writable" @click="analyze">更新 AI 分析</button>
            <button class="button button-primary" @click="go(step + 1)">{{ step === 1 ? '进入草稿复核' : '前往报告下载' }} →</button>
          </div>
        </header>
        <p v-if="availability.disabled.value" class="inline-note">智能体已停用。可查看既有案件。 <button class="text-button" @click="availability.refresh">刷新状态</button></p>
        <div v-if="error || stale" class="dd-notice dd-save-error" role="alert">{{ error || '请刷新案件后继续。' }}
          <button v-if="!disconnected" class="text-button" :disabled="loading || busy" @click="refresh">刷新案件</button></div>
        <p v-if="deletionError" class="field-error" role="alert">{{ deletionError }}</p>
        <div v-for="item in pendingDeletions" :key="item.session_id" class="dd-notice">案件删除待确认
          <button class="text-button" :disabled="busy || loading || deleting" @click="retryDeletion(item.session_id)">重试清理</button></div>
        <p v-if="loading" class="muted" role="status">正在读取案件…</p>

        <CaseIntake v-show="step === 0" :key="current?.id ?? 'create'" :initial="current ?? undefined"
          :disabled="!writable" :save="saveIntake" @saved="go(1)" />
        <section v-if="!current && !loading && step" class="dd-card">
          <p>请先建档，或从案件列表中选择已有案件。</p>
          <button class="button" @click="go(0)">前往建档与材料</button>
        </section>
        <template v-if="current">
          <div v-if="step === 1" class="dd-stack">
            <p class="small muted">点击文件名查看原件，点击分类可手动调整。识别时，所选模型将读取材料文字，支持视觉的模型还会读取部分页面图像。</p>
              <CaseMaterials :key="current.id" :record="current" :disabled="!writable" :failed="failed"
                @upload="upload" @retry-upload="retryUpload" @retry="ids => run('retry', ids)"
                @change="(id, change) => update((c, signal) => api.updateMaterial(c, id, change, signal))" />

          </div>
          <KeepAlive :key="current.id">
          <CaseReview v-if="step === 2" :save-finance="saveFinance" @materials="go(1)" :key="current.id" :record="current" :pending="pending"
            :disabled="!writable && !saving" @change="change" @photo="photo" @next="go(3)" />
          </KeepAlive>
          <CaseReportPreview v-if="step === 3" :record="current" :disabled="!writable || downloading"
            :downloading="downloading" :error="downloadError" @review="go(2)" @download="getReport" />
        </template>
      </div>
    </div>
    <ConfirmDialog :open="!!confirmation" title="永久删除案件？" confirm-label="永久删除" variant="danger"
      :subject="confirmation?.company_name" subject-label="案件" @update:open="open => { if (!open) confirmation = undefined }" @confirm="confirm">
      <p>将永久删除案件、材料原件和草稿。</p>
    </ConfirmDialog>
  </section>
</template>
