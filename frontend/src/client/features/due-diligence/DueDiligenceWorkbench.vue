<script setup lang="ts">
import { computed, nextTick, onDeactivated, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowLeft, FolderOpen, Menu, Plus, Trash2 } from '@lucide/vue'
import ThemeSwitcher from '../../../shared/components/ThemeSwitcher.vue'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import PlatformBrand from '../../../shared/components/PlatformBrand.vue'
import AccountMenu from '../../../shared/identity/AccountMenu.vue'
import { useAgentAvailability } from '../agent-directory/useAgentAvailability'
import ModelSelector from '../../components/workbench/ModelSelector.vue'
import WorkbenchSteps from '../../components/workbench/WorkbenchSteps.vue'
import AttachmentPreview from '../conversation-assistant/AttachmentPreview.vue'
import type { FileView } from '../conversation-assistant/types'
import CaseIntake from './CaseIntake.vue'
import CaseMaterials from './CaseMaterials.vue'
import CaseReview from './CaseReview.vue'
import CaseDialog from './CaseDialog.vue'
import { useCases } from './useCases'
import { useCaseDownload } from './useCaseDownload'
import * as api from './api'
import { fieldLabel, loans, phases, variants, type Evidence, type FieldEdit, type Intake, type Report, type ReportKind, type ReviewIssue, type Variant } from './types'
import './workbench.css'

defineOptions({ name: 'DueDiligenceWorkbench' })
const availability = useAgentAvailability(() => 'due_diligence')
const { cases, current, next, modelId, busy, loading, stale, error, progress, disconnected, failed, writable, deletions,
  loadList, select, refresh, newCase, save, update, upload, retryUpload, run, cancel, report, reconnect } = useCases(() => availability.disabled.value)
const { deleting, pendingDeletions, deletionError, deleteSession, retryDeletion } = deletions
const { download, downloading, downloadError } = useCaseDownload(() => current.value?.id)
const editing = ref(false)
const steps = ['建档与材料', '识别与核验', '报告确认']
const pane = ref<'materials' | 'review' | 'report'>('materials')
const step = computed(() => !current.value || editing.value ? 0 : pane.value === 'report' ? 2 : 1)
const mobileList = ref(false)
const evidence = ref<Evidence>()
const viewport = ref<HTMLElement>()
const heading = ref<HTMLElement>()
const reviewDetail = ref<HTMLElement>()
const reviewPanel = ref<InstanceType<typeof CaseReview>>()
const materialsPanel = ref<InstanceType<typeof CaseMaterials>>()
const activeIssue = ref('')
const archivedFile = ref<FileView>()
const confirmation = ref<{ id: string; revision: number; kind: ReportKind | 'delete' }>()
watch(() => current.value?.id, () => {
  mobileList.value = false
  editing.value = false
  evidence.value = undefined
  activeIssue.value = ''
  archivedFile.value = undefined
  confirmation.value = undefined
  if (viewport.value) viewport.value.scrollTop = 0
})
watch(() => current.value?.phase, phase => {
  pane.value = phase === 'generated' ? 'report' : phase === 'review' ? 'review' : 'materials'
})
onDeactivated(() => { confirmation.value = undefined; evidence.value = undefined; archivedFile.value = undefined; mobileList.value = false })

interface ReviewItem { key: string; title: string; issues: ReviewIssue[]; field?: string; material?: string; state: string }
const reviewItems = computed(() => {
  const items = new Map<string, ReviewItem>()
  const record = current.value
  if (!record) return []
  for (const issue of record.issues) {
    const key = issue.field_key ? 'field:' + issue.field_key : issue.material_id ? 'material:' + issue.material_id : issue.code
    const grouped = items.get(key)
    if (grouped) { grouped.issues.push(issue); continue }
    const field = issue.field_key && record.fields[issue.field_key] ? issue.field_key : undefined
    const file = record.materials.find(material => material.id === issue.material_id)
    const title = issue.field_key ? fieldLabel(issue.field_key) : file?.file_name ||
      issue.label || issue.message.replace(/^(待补或待核验|案件适用条件尚缺)[：:]\s*/, '')
    items.set(key, { key, title, issues: [issue], field, material: file?.id,
      state: field || file ? '待核验' : '待补材料' })
  }
  return [...items.values()]
})
const selectedIssue = computed(() => reviewItems.value.find(item => item.key === activeIssue.value) ??
  reviewItems.value.find(item => item.field) ?? reviewItems.value[0])
const reportAvailable = computed(() => current.value?.phase === 'review' || current.value?.phase === 'generated')
const canStart = computed(() => current.value?.materials.some(material => material.included))
const runAction = computed(() => current.value?.has_assessment ? 'reassess' : 'recognize')

async function openPane(value: typeof pane.value, material?: string) {
  pane.value = value
  await nextTick()
  if (viewport.value) viewport.value.scrollTop = 0
  if (value === 'materials' && material) materialsPanel.value?.focusMaterial(material)
  else heading.value?.focus()
}
async function openIssue(key: string) {
  activeIssue.value = key
  await nextTick()
  const field = selectedIssue.value?.field
  if (field && writable.value) await reviewPanel.value?.openField(field)
  else reviewDetail.value?.focus()
}
async function openMaterialsForIssue() {
  await openPane('materials', selectedIssue.value?.material)
  if (!selectedIssue.value?.material) materialsPanel.value?.focusMaterial()
}
function selectNew() {
  editing.value = false
  mobileList.value = false
  newCase()
}
async function saveIntake(intake: Intake, files: File[]) {
  if (!await save(intake)) return false
  if (files.length) await upload(files)
  else await refresh()
  return true
}
function saveField(edit: FieldEdit) {
  return Promise.resolve(update((c, signal) => api.reviewCase(c, [edit], signal)))
}
function ask(kind: ReportKind | 'delete') {
  const c = current.value
  if (c) confirmation.value = { id: c.id, revision: c.revision, kind }
}
async function confirm() {
  const intent = confirmation.value
  const c = current.value
  if (!intent || c?.id !== intent.id || c.revision !== intent.revision) { confirmation.value = undefined; return }
  confirmation.value = undefined
  if (intent.kind === 'delete') await deleteSession(intent.id)
  else await report(intent.kind)
}
function getReport(version: Report, variant: Variant) {
  const c = current.value
  if (!c) return
  const extension = variant === 'bundle' ? 'zip' : variant === 'evidence' ? 'json' : 'docx'
  void download(c.company_name + '-V' + version.version + '-' + variants[variant] + '.' + extension,
    signal => api.downloadReport(c.id, version.version, variant, signal))
}
</script>
<template>
  <section class="conversation-page dd-workspace" :class="{ 'dd-list-open': mobileList }">
    <aside class="dd-sidebar" aria-label="案件列表">
      <PlatformBrand />
      <div class="dd-card-title"><h2>案件列表</h2><button type="button" class="dd-mobile text-button" @click="mobileList = false">返回案件</button></div>
      <button class="button" type="button" :disabled="busy || loading || deleting || availability.disabled.value" @click="selectNew"><Plus :size="16" aria-hidden="true" /> 新建案件</button>
      <nav class="dd-cases" aria-label="选择案件">
        <button v-for="c in cases" :key="c.id" :data-case-id="c.id" type="button" :disabled="busy || deleting"
          :aria-current="c.id === current?.id ? 'page' : undefined" @click="select(c.id)">
          <strong>{{ c.company_name || '历史档案' }}</strong><span>{{ phases[c.phase] }}</span></button>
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
      <div v-if="(current || !loading) && current?.phase !== 'archived'" class="dd-progress-header">
        <WorkbenchSteps :steps="steps" :current="step" label="尽调进度" />
      </div>
      <div ref="viewport" class="dd-content">
        <header class="dd-heading"><div><p v-if="current" class="dd-phase"><FolderOpen :size="16" aria-hidden="true" /> {{ phases[current.phase] }}</p>
          <h1 ref="heading" tabindex="-1">{{ current?.company_name || (current?.phase === 'archived' ? '历史档案' : '新建授信尽调案件') }}</h1>
          <p v-if="current && current.phase !== 'archived'" class="muted">{{ loans[0] }} · {{ current.amount_wan }} 万元</p>
          <p v-else-if="!current && !loading" class="muted">填写申请方案并添加调查材料，识别结果经人工核验后生成授信报告。</p></div>
          <div v-if="current" class="dd-actions">
            <button v-if="current.phase !== 'archived'" class="button" :disabled="!writable" @click="editing = !editing">更正建档</button>
            <button aria-label="删除案件" class="icon-button" :disabled="busy || loading || deleting || !!current.active_run_id" @click="ask('delete')"><Trash2 :size="16" /></button>
          </div>
        </header>
        <p v-if="availability.disabled.value" class="inline-note">智能体已停用。可查看既有案件及报告。 <button class="text-button" @click="availability.refresh">刷新状态</button></p>
        <div v-if="error || stale" class="dd-notice" role="alert">{{ error || '请刷新案件后继续。' }}
          <button v-if="!disconnected" class="text-button" :disabled="loading || busy" @click="refresh">刷新案件</button></div>
        <p v-if="deletionError" class="field-error" role="alert">{{ deletionError }}</p>
        <div v-for="item in pendingDeletions" :key="item.session_id" class="dd-notice">案件删除待确认
          <button class="text-button" :disabled="busy || loading || deleting" @click="retryDeletion(item.session_id)">重试清理</button></div>
        <p v-if="loading" class="muted" role="status">正在读取案件…</p>
        <div v-if="current?.active_run_id || progress" class="dd-notice" role="status">{{ progress || '正在处理材料…' }}
          <button v-if="disconnected" class="text-button" @click="reconnect">重连任务</button>
          <button v-if="current?.active_run_id" class="text-button" :disabled="busy || loading" @click="cancel">停止识别</button></div>
        <CaseIntake v-if="editing || (!current && !loading)" :key="current?.id ?? 'create'" :initial="current ?? undefined"
          :disabled="!writable" :save="saveIntake" @cancel="editing = false" @saved="editing = false" />
        <template v-if="current?.phase === 'archived'">
          <section class="dd-card"><h2>历史记录</h2>
            <article v-for="m in current.archived_messages" :key="m.message_id" class="dd-row"><strong>{{ m.role === 'user' ? '调查人' : '尽调助手' }}</strong>
              <p class="dd-text">{{ m.content }}</p></article><p v-if="!current.archived_messages?.length" class="muted">没有历史消息。</p></section>
          <section class="dd-card"><h2>归档附件</h2>
            <button v-for="f in current.archived_files" :key="f.file_id" class="button" @click="archivedFile = f">{{ f.original_name }}</button>
            <p v-if="!current.archived_files?.length" class="muted">没有归档附件。</p></section>
          <AttachmentPreview v-if="archivedFile" :file="archivedFile" :session-id="current.id" @close="archivedFile = undefined" />
        </template>
        <template v-else-if="current && !editing">
          <template v-if="pane === 'materials'">
            <div class="dd-intake-layout">
              <CaseMaterials ref="materialsPanel" :key="current.id" :record="current" :disabled="!writable" :failed="failed"
                @upload="upload" @retry-upload="retryUpload" @retry="id => run('retry', [id])"
                @change="(id, change) => update((c, signal) => api.updateMaterial(c, id, change, signal))" />
              <section class="dd-card"><h2>识别前检查</h2>
                <p class="muted small">点文件名可预览原件。已知类别可先指定，其余由识别结果给出候选。</p>
                <p class="muted small">识别完成后可逐项核验证据；补件、换件或改变分类后请重新评估。</p></section>
            </div>
            <div class="dd-page-actions">
              <button v-if="reportAvailable" class="button dd-start-action" @click="openPane('review')"><ArrowLeft :size="16" aria-hidden="true" />返回核验</button>
              <button v-else class="button dd-start-action" :disabled="!writable" @click="editing = true"><ArrowLeft :size="16" aria-hidden="true" />上一步</button>
              <button v-if="current.reports.length" class="text-button" @click="openPane('report')">查看报告版本</button>
              <ModelSelector v-model="modelId" :disabled="!writable" />
              <button class="button button-primary" :disabled="!writable || !canStart" @click="run(runAction)">{{ runAction === 'reassess' ? '重新评估' : '开始识别' }}</button>
            </div>
          </template>
          <div v-if="reportAvailable" v-show="pane === 'review'" class="dd-stack">
            <div class="dd-notice dd-review-summary">
              <strong>{{ reviewItems.length ? `待处理 ${reviewItems.length} 项` : '本次核验已完成' }}</strong>
              <p class="muted small">{{ reviewItems.length ? '生成正式报告前，请补齐材料并核验关键字段。' : '可以进入报告确认。' }}</p>
            </div>
            <div class="dd-review-layout">
              <section aria-label="待处理事项" class="dd-card">
                <h2>待处理事项</h2>
                <p v-if="!reviewItems.length" class="muted small">当前没有待处理事项。</p>
                <div class="dd-review-queue">
                  <button v-for="item in reviewItems" :key="item.key" class="button" type="button" :aria-pressed="selectedIssue?.key === item.key"
                    @click="openIssue(item.key)"><span>{{ item.title }}</span><small>{{ item.state }}</small></button>
                </div>
              </section>
              <div ref="reviewDetail" class="dd-stack dd-review-detail" tabindex="-1">
                <section v-if="selectedIssue" class="dd-card">
                  <h2>{{ selectedIssue.title }} · {{ selectedIssue.state }}</h2>
                  <p v-for="message in [...new Set(selectedIssue.issues.map(issue => issue.message))]" :key="message" class="muted small">{{ message }}</p>
                  <button v-if="!selectedIssue.field || selectedIssue.material" class="button" type="button"
                    @click="openMaterialsForIssue">{{ selectedIssue.material ? '查看材料' : '前往补件' }}</button>
                </section>
                <CaseReview v-show="!selectedIssue || !!selectedIssue.field" ref="reviewPanel" :key="current.id" :record="current"
                  :target-field="selectedIssue?.field" :disabled="!writable" :save="saveField" @evidence="evidence = $event" />
                <section v-if="Object.values(current.fields).some(field => field.confirmed)" class="dd-card"><h2>已核验字段</h2>
                  <p v-for="([key, field]) in Object.entries(current.fields).filter(([, field]) => field.confirmed)" :key="key" class="muted small">{{ fieldLabel(key) }} · {{ field.value }}</p>
                </section>
              </div>
            </div>
            <div class="dd-page-actions">
              <button class="button dd-start-action" type="button" @click="openPane('materials')"><ArrowLeft :size="16" aria-hidden="true" />返回材料</button>
              <button class="button button-primary" type="button" @click="openPane('report')">进入报告确认</button>
            </div>
          </div>
          <div v-if="pane === 'report'" class="dd-stack">
              <section class="dd-card"><h2>生成报告</h2>
                <div class="dd-card-title"><div><strong>草稿</strong><p class="muted small">{{ current.draft_ready ? '保留已有结论，并标记待补事项。' : '请先提供可核验材料并确认借款主体。' }}</p></div>
                  <button class="button" :disabled="!writable || !current.draft_ready" @click="ask('draft')">生成草稿</button></div>
                <div class="dd-card-title"><div><strong>正式报告</strong><p class="muted small">{{ current.formal_ready ? '关键字段和材料已核验。' : '请返回核验并处理正式报告的阻断事项。' }}</p></div>
                  <button class="button button-primary" :disabled="!writable || !current.formal_ready" @click="ask('formal')">生成正式报告</button></div>
              </section>
              <section v-if="current.reports.length" class="dd-card"><h2>报告版本</h2>
                <article v-for="r in current.reports" :key="r.version" class="dd-row"><strong>V{{ r.version }} · {{ r.kind === 'formal' ? '正式报告' : '草稿' }}</strong>
                  <p class="muted small">{{ r.created_at }}</p><div class="dd-actions">
                    <button v-for="(label, variant) in variants" :key="variant" class="text-button" :disabled="downloading" @click="getReport(r, variant)">{{ label }}</button>
                  </div></article><p v-if="downloadError" class="field-error" role="alert">{{ downloadError }} 请重试该版本的下载。</p></section>
            <div class="dd-page-actions"><button class="button dd-start-action" @click="openPane(reportAvailable ? 'review' : 'materials')">
              <ArrowLeft :size="16" aria-hidden="true" />{{ reportAvailable ? '返回核验' : '返回材料' }}</button></div>
          </div>
        </template>
      </div>
    </div>
    <CaseDialog v-if="evidence" title="证据预览" wide @close="evidence = undefined">
      <strong>{{ evidence.file_name }} · {{ evidence.locator }}</strong><p class="dd-text">{{ evidence.text }}</p>
    </CaseDialog>
    <ConfirmDialog :open="!!confirmation" :title="confirmation?.kind === 'delete' ? '永久删除案件？' : confirmation?.kind === 'formal' ? '确认生成正式报告？' : '确认生成草稿？'"
      :confirm-label="confirmation?.kind === 'delete' ? '永久删除' : '确认生成'" :variant="confirmation?.kind === 'delete' ? 'danger' : 'default'"
      :subject="current?.company_name" subject-label="案件" @update:open="open => { if (!open) confirmation = undefined }" @confirm="confirm">
      <p>{{ confirmation?.kind === 'delete' ? '将永久删除案件、历史记录、原件和报告版本。' : '我已核对本次审稿字段及证据，同意以当前修订生成报告版本。' }}</p>
    </ConfirmDialog>
  </section>
</template>
