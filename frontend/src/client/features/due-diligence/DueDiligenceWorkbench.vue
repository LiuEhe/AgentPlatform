<script setup lang="ts">
import { computed, nextTick, onDeactivated, ref, useId, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowLeft, FolderOpen, Menu, Plus, Square, Trash2 } from '@lucide/vue'
import ThemeSwitcher from '../../../shared/components/ThemeSwitcher.vue'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import PlatformBrand from '../../../shared/components/PlatformBrand.vue'
import AccountMenu from '../../../shared/identity/AccountMenu.vue'
import { useAgentAvailability } from '../agent-directory/useAgentAvailability'
import ModelSelector from '../../components/workbench/ModelSelector.vue'
import WorkbenchSteps from '../../components/workbench/WorkbenchSteps.vue'
import AttachmentPreview from '../conversation-assistant/AttachmentPreview.vue'
import type { FileView } from '../conversation-assistant/types'
import CaseAnalysis from './CaseAnalysis.vue'
import CaseIntake from './CaseIntake.vue'
import CaseMaterials from './CaseMaterials.vue'
import CaseReportPreview from './CaseReportPreview.vue'
import CaseReview from './CaseReview.vue'
import CaseReviewGuide from './CaseReviewGuide.vue'
import CaseDialog from './CaseDialog.vue'
import { confirmableFieldEdit, evidenceForField, reviewChecklist, type ReviewItem } from './reviewChecklist'
import { useCases } from './useCases'
import { useCaseDownload } from './useCaseDownload'
import * as api from './api'
import { loans, materialAccept, phases, variants, type CaseView, type Evidence, type FieldEdit, type Intake, type Report, type ReportKind, type Variant } from './types'
import './workbench.css'

defineOptions({ name: 'DueDiligenceWorkbench' })
const availability = useAgentAvailability(() => 'due_diligence')
const { cases, current, next, modelId, busy, loading, stale, error, progress, disconnected, failed, writable, deletions,
  loadList, select, refresh, newCase, save, update, upload, retryUpload, run, cancel, report, reconnect } = useCases(() => availability.disabled.value)
const { deleting, pendingDeletions, deletionError, deleteSession, retryDeletion } = deletions
const { download, downloading, downloadError } = useCaseDownload(() => current.value?.id)
const editing = ref(false)
const steps = ['建档与材料', '企业分析', '调查复核', '报告确认']
const pane = ref<'materials' | 'analysis' | 'review' | 'report'>('materials')
const step = computed(() => !current.value || editing.value || pane.value === 'materials' ? 0 : pane.value === 'report' ? 3 : pane.value === 'analysis' ? 1 : 2)
const mobileList = ref(false)
const evidence = ref<Evidence>()
const viewport = ref<HTMLElement>()
const heading = ref<HTMLElement>()
const reviewDetail = ref<HTMLElement>()
const materialsPanel = ref<InstanceType<typeof CaseMaterials>>()
const reviewPicker = ref<HTMLInputElement>()
let reviewUploadTarget: { caseId: string; typeId?: string } | undefined
const activeIssue = ref('')
const reviewEdits = ref<Record<string, FieldEdit>>({})
const reviewSaved = ref(0)
const archivedFile = ref<FileView>()
const creditOpen = ref(false)
const creditDetailsId = useId()
const confirmation = ref<{ id: string; kind: 'delete'; subject: string } | { id: string; revision: number; kind: 'formal'; subject: string }>()
watch(() => current.value?.id, () => {
  mobileList.value = false
  editing.value = false
  evidence.value = undefined
  activeIssue.value = ''
  reviewEdits.value = {}
  reviewSaved.value = 0
  reviewUploadTarget = undefined
  archivedFile.value = undefined
  creditOpen.value = false
  confirmation.value = undefined
  if (viewport.value) viewport.value.scrollTop = 0
})
watch(() => current.value?.phase, phase => {
  pane.value = phase === 'generated' ? 'report' : phase === 'review' ? current.value?.analysis ? 'analysis' : 'review' : 'materials'
})
onDeactivated(() => { confirmation.value = undefined; evidence.value = undefined; archivedFile.value = undefined; mobileList.value = false })

const checklist = computed(() => current.value ? reviewChecklist(current.value) : { pending: [], missing: [], confirmed: [], blank: [] })
const governanceItem = computed(() => current.value?.credit_lookup
  ? checklist.value.missing.find(item => item.group === 'MISSING_GOVERNANCE') : undefined)
const reviewGaps = computed(() => checklist.value.missing.filter(item => item !== governanceItem.value))
const reviewSections = computed(() => [
  { label: '待核对字段', items: checklist.value.pending },
  { label: '可手工填写', items: checklist.value.blank },
  { label: '待补内容', items: reviewGaps.value },
  { label: '已确认字段', items: checklist.value.confirmed },
].filter(section => section.items.length))
const selectedIssue = computed(() => reviewSections.value.flatMap(section => section.items).find(item => item.key === activeIssue.value) ??
  checklist.value.pending.find(item => item.hasEvidence) ??
  (current.value?.phase === 'collecting' ? checklist.value.blank[0] : undefined) ??
  reviewGaps.value[0] ?? checklist.value.pending[0] ??
  checklist.value.blank[0] ?? checklist.value.confirmed[0])
const activeEdit = computed(() => selectedIssue.value?.field ? reviewEdits.value[selectedIssue.value.field] : undefined)
const editedFields = computed(() => Object.values(reviewEdits.value).filter(edit => edit.value.trim()))
const savableEdits = computed(() => {
  const record = current.value
  if (!record) return []
  return editedFields.value.filter(edit =>
    !edit.evidence_ids.length || edit.evidence_ids.every(id => evidenceForField(record, edit.field_key)
      .some(source => source.evidence_id === id && source.value === edit.value.trim() && !source.mixed_subjects)),
  )
})
const reviewBatch = computed(() => {
  const record = current.value
  if (!record) return []
  const candidates = Object.keys(record.fields).flatMap(key => {
    if (reviewEdits.value[key]) return []
    const edit = confirmableFieldEdit(record, key)
    return edit ? [edit] : []
  })
  return [...savableEdits.value.map(edit => ({ ...edit, value: edit.value.trim() })), ...candidates]
})
const reviewSummary = computed(() => {
  const { pending, confirmed } = checklist.value
  return [pending.length && `${pending.length} 个字段待核对`, confirmed.length && `${confirmed.length} 个字段已确认`,
    reviewGaps.value.length && `${reviewGaps.value.length} 项内容待补`, governanceItem.value && '股权资料待补'].filter(Boolean).join(' · ')
})
const reportAvailable = computed(() => current.value?.phase === 'review' || current.value?.phase === 'generated')
const canStart = computed(() => current.value?.materials.some(material => material.included))
const runAction = computed(() => current.value?.has_assessment ? 'reassess' : 'recognize')
const runProgress = computed(() => {
  const match = /^已处理 (\d+)\/(\d+) 份材料/.exec(progress.value)
  if (!match || !current.value?.active_run_id) return undefined
  const done = Number(match[1]), total = Number(match[2])
  return total > 0 && done <= total ? { done, total } : undefined
})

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
  const detail = reviewDetail.value
  if (!detail) return
  detail.scrollTop = 0
  detail.focus({ preventScroll: true })
}
async function classifyMaterial(id: string) {
  await openPane('materials', id)
  materialsPanel.value?.openCategory(id)
}
async function previewMaterial(id: string) {
  await openPane('materials', id)
  materialsPanel.value?.openMaterial(id)
}
function rowState(item: ReviewItem) {
  if (item.field && reviewEdits.value[item.field]?.value.trim()) return '待保存'
  if (item.state === 'blank') return ''
  if (item.state === 'confirmed') return ''
  if (item.state === 'missing') return item.guide || item.fields.length ? '待补证据' : '待处理'
  if (item.conflict) return '候选值冲突'
  return item.hasEvidence ? '待核对' : '待补证据'
}
function pickReviewFiles(item?: ReviewItem) {
  if (!item || !current.value || !writable.value || !reviewPicker.value) return
  const preferred = item.guide?.typeId
  const typeId = preferred && current.value.selectable_material_types?.includes(preferred) ? preferred : undefined
  reviewUploadTarget = { caseId: current.value.id, typeId }
  reviewPicker.value.click()
}
function acceptReviewFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const target = reviewUploadTarget
  reviewUploadTarget = undefined
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (writable.value && target && target.caseId === current.value?.id && files.length)
    void upload(files, undefined, target.typeId)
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
function stageEdit(edit: FieldEdit) {
  reviewEdits.value[edit.field_key] = edit
  reviewSaved.value = 0
}
async function saveReview() {
  const batch = reviewBatch.value
  const id = current.value?.id
  if (!batch.length || !writable.value) return false
  if (!await update((c, signal) => api.reviewCase(c, batch, signal)) || current.value?.id !== id) return false
  for (const edit of batch) delete reviewEdits.value[edit.field_key]
  reviewSaved.value = batch.length
  return true
}
async function openReport() {
  if (savableEdits.value.length && !await saveReview()) return
  await openPane('report')
}
function ask(kind: ReportKind) {
  const c = current.value
  if (!c) return
  if (kind === 'draft') void exportReport(c.id, kind)
  else confirmation.value = { id: c.id, revision: c.revision, kind, subject: c.company_name }
}
function askDelete(c: CaseView) {
  confirmation.value = { id: c.id, kind: 'delete', subject: c.company_name || '历史档案' }
}
async function confirm() {
  const intent = confirmation.value
  confirmation.value = undefined
  if (!intent) return
  if (intent.kind === 'delete') {
    if (cases.value.some(c => c.id === intent.id && !c.active_run_id)) await deleteSession(intent.id)
  } else if (current.value?.id === intent.id && current.value.revision === intent.revision) {
    await exportReport(intent.id, intent.kind)
  }
}
async function exportReport(id: string, kind: ReportKind) {
  const version = await report(kind)
  if (version && current.value?.id === id) getReport(version, 'business')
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
        <div v-for="c in cases" :key="c.id" class="dd-case-row" :class="{ active: c.id === current?.id }">
          <button :data-case-id="c.id" class="dd-case-select" type="button" :disabled="busy || deleting"
            :aria-current="c.id === current?.id ? 'page' : undefined" @click="select(c.id)">
            <strong>{{ c.company_name || '历史档案' }}</strong><span>{{ phases[c.phase] }}</span></button>
          <button class="icon-button history-delete" type="button" :disabled="busy || loading || deleting || c.phase === 'processing'"
            :aria-label="`删除案件：${c.company_name || '历史档案'}`" @click="askDelete(c)"><Trash2 :size="16" aria-hidden="true" /></button>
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
      <div v-if="(current || !loading) && current?.phase !== 'archived'" class="dd-progress-header">
        <WorkbenchSteps :steps="steps" :current="step" label="尽调进度" />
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
              <Square :size="16" aria-hidden="true" />停止识别
            </button>
          </div>
        </div>
      </div>
      <div ref="viewport" class="dd-content" :class="{ 'dd-review-open': pane === 'review' }">
        <header class="dd-heading"><div><p v-if="current" class="dd-phase"><FolderOpen :size="16" aria-hidden="true" /> {{ phases[current.phase] }}</p>
          <h1 ref="heading" tabindex="-1">{{ current?.company_name || (current?.phase === 'archived' ? '历史档案' : '新建授信尽调案件') }}</h1>
          <p v-if="current && current.phase !== 'archived'" class="muted">{{ loans[0] }} · {{ current.amount_wan }} 万元</p>
          <p v-else-if="!current && !loading" class="muted">填写申请方案并添加调查材料，核对草稿字段后生成授信报告。</p></div>
          <div v-if="current" class="dd-actions">
            <button v-if="current.phase !== 'archived'" class="button" :disabled="!writable" @click="editing = !editing">更正建档</button>
          </div>
        </header>
        <p v-if="availability.disabled.value" class="inline-note">智能体已停用。可查看既有案件及报告。 <button class="text-button" @click="availability.refresh">刷新状态</button></p>
        <div v-if="error || stale" class="dd-notice" role="alert">{{ error || '请刷新案件后继续。' }}
          <button v-if="!disconnected" class="text-button" :disabled="loading || busy" @click="refresh">刷新案件</button></div>
        <p v-if="deletionError" class="field-error" role="alert">{{ deletionError }}</p>
        <div v-for="item in pendingDeletions" :key="item.session_id" class="dd-notice">案件删除待确认
          <button class="text-button" :disabled="busy || loading || deleting" @click="retryDeletion(item.session_id)">重试清理</button></div>
        <p v-if="loading" class="muted" role="status">正在读取案件…</p>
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
          <section v-if="current.credit_lookup && (pane === 'materials' || pane === 'review')" class="dd-card" aria-label="模拟征信">
            <div class="dd-card-title">
              <div><h2>征信查询</h2><p class="muted small">模拟数据，仅用于联调。<span v-if="pane === 'review' && governanceItem">股权正式资料待补。</span></p></div>
              <button class="button" type="button" :aria-expanded="creditOpen" :aria-controls="creditDetailsId"
                @click="creditOpen = !creditOpen">{{ creditOpen ? '收起模拟详情' : '查看模拟详情' }}</button>
            </div>
            <div v-show="creditOpen" :id="creditDetailsId" class="dd-stack">
              <dl class="dd-guide">
                <div><dt>查询主体</dt><dd>{{ current.credit_lookup.subject_name }}</dd></div>
                <div><dt>样例报告日期</dt><dd>{{ current.credit_lookup.report_date }}</dd></div>
              </dl>
              <article v-for="(account, index) in current.credit_lookup.accounts" :key="index" class="dd-row">
                <strong>{{ account.institution }} · {{ account.kind }} · {{ account.status }}</strong>
                <p class="muted small">余额 {{ account.balance_yuan }} 元 · 逾期 {{ account.overdue_yuan }} 元</p>
              </article>
              <section class="dd-guide-materials" aria-label="模拟股权与实际控制人">
                <h2>股权与实际控制人（模拟）</h2>
                <dl class="dd-guide">
                  <div><dt>实际控制人</dt><dd>{{ current.credit_lookup.ownership.actual_controller }}</dd></div>
                  <div v-for="holder in current.credit_lookup.ownership.shareholders" :key="holder.name">
                    <dt>股东</dt><dd>{{ holder.name }} · {{ holder.share_percent }}%</dd>
                  </div>
                </dl>
              </section>
              <CaseReviewGuide v-if="pane === 'review' && governanceItem" :item="governanceItem"
                :materials="current.materials" :disabled="!writable" title="股权正式核验"
                @preview="previewMaterial" @classify="classifyMaterial" @supplement="pickReviewFiles(governanceItem)" />
            </div>
          </section>
          <CaseAnalysis v-if="current.analysis && pane === 'analysis'" :key="current.id" :data="current.analysis"
            :record="current" :disabled="!writable" @materials="openPane('materials')" @review="openPane('review')"
            @preview="previewMaterial" @refresh="run('reassess')" @edit="value => update((c, signal) => api.editAnalysis(c, value, signal))" />
          <template v-if="pane === 'materials'">
            <div class="dd-intake-layout">
              <CaseMaterials ref="materialsPanel" :key="current.id" :record="current" :disabled="!writable" :failed="failed"
                @upload="upload" @retry-upload="retryUpload" @retry="ids => run('retry', ids)"
                @change="(id, change) => update((c, signal) => api.updateMaterial(c, id, change, signal))" />
              <section class="dd-card"><h2>材料识别</h2>
                <p class="muted small">所选模型会读取材料文字，判断未分类材料的类型并提取字段。支持视觉时还会读取部分页面图像。</p>
                <p class="muted small">点文件名可查看原件。补件、换件或改变分类后，请点「重新评估」。</p></section>
            </div>
            <div class="dd-page-actions">
              <button v-if="reportAvailable" class="button dd-start-action" @click="openPane('review')"><ArrowLeft :size="16" aria-hidden="true" />返回草稿审阅</button>
              <button v-else class="button dd-start-action" :disabled="!writable" @click="editing = true"><ArrowLeft :size="16" aria-hidden="true" />上一步</button>
              <button v-if="current.draft_ready && !reportAvailable" class="button" type="button" @click="openPane('review')">填写草稿</button>
              <button v-if="current.draft_ready || current.reports.length" class="button" type="button" @click="openReport">
                {{ current.draft_ready ? '查看报告预览' : '查看报告版本' }}
              </button>
              <button v-if="current.analysis" class="button" @click="openPane('analysis')">企业分析</button>
              <div class="dd-run-controls">
                <ModelSelector v-model="modelId" :disabled="!writable" />
                <button class="button button-primary" :disabled="!writable || !canStart" @click="run(runAction)">{{ runAction === 'reassess' ? '重新评估' : '开始识别' }}</button>
              </div>
            </div>
          </template>
          <div v-if="current.draft_ready || reportAvailable || current.has_assessment || activeIssue.startsWith('field:')"
            v-show="pane === 'review'" class="dd-stack">
            <div class="dd-notice dd-review-summary dd-card-title">
              <div><strong>{{ reviewSummary || '暂无可审阅的草稿字段' }}</strong>
                <p v-if="reviewSaved" class="muted small" role="status">已保存 {{ reviewSaved }} 个字段。</p>
                <p v-else class="muted small">整案保存会提交填写的值及证据一致的候选，共 {{ reviewBatch.length }} 个字段。</p>
                <p v-if="editedFields.length > savableEdits.length" class="muted small">部分填写值引用的证据已变化，可重新选择证据后保存。</p></div>
              <div class="dd-actions">
                <button v-if="current.analysis" class="button" @click="openPane('analysis')">企业分析</button>
                <button v-if="current.draft_ready" class="button" type="button" @click="openReport">查看报告预览</button>
                <button class="button button-primary" type="button" :disabled="!writable || !reviewBatch.length" @click="saveReview">保存全部</button>
              </div>
            </div>
            <div v-for="(row, index) in failed" :key="index" class="dd-notice" role="alert">
              {{ row.file.name }} · {{ row.message }}
              <button class="text-button" :disabled="!writable" @click="retryUpload(row)">重试上传</button>
            </div>
            <div class="dd-review-layout">
              <nav v-if="reviewSections.length" class="dd-card dd-review-navigation" aria-label="草稿审阅清单">
                <section v-for="section in reviewSections" :key="section.label" :aria-label="section.label" class="dd-review-group">
                  <h2>{{ section.label }} <small class="muted">{{ section.items.length }}</small></h2>
                  <div class="dd-review-queue">
                    <button v-for="item in section.items" :key="item.key" class="button" type="button" :aria-pressed="selectedIssue?.key === item.key"
                      :data-review-group="item.group" @click="openIssue(item.key)"><span>{{ item.title }}</span><small v-if="rowState(item)">{{ rowState(item) }}</small></button>
                  </div>
                </section>
              </nav>
              <div ref="reviewDetail" class="dd-stack dd-review-detail" tabindex="-1">
                <CaseReviewGuide v-if="selectedIssue && !selectedIssue.field" :item="selectedIssue"
                  :materials="current.materials" :disabled="!writable"
                  @preview="previewMaterial" @classify="classifyMaterial" @supplement="pickReviewFiles(selectedIssue)" />
                <input ref="reviewPicker" type="file" multiple hidden :accept="materialAccept" :disabled="!writable" @change="acceptReviewFiles" />
                <CaseReview v-show="!!selectedIssue?.field" :key="current.id" :record="current"
                  :item="selectedIssue" :disabled="!writable" :edit="activeEdit" @edit="stageEdit" @evidence="evidence = $event" />
              </div>
            </div>
            <div class="dd-page-actions">
              <button class="button dd-start-action" type="button" @click="openPane('materials')"><ArrowLeft :size="16" aria-hidden="true" />返回材料</button>
              <button class="button" type="button" @click="openReport">进入报告确认</button>
            </div>
          </div>
          <div v-if="pane === 'report'" class="dd-stack">
              <button v-if="current.analysis" class="text-button" @click="openPane('analysis')">返回企业分析</button>
              <CaseReportPreview :key="current.id" :record="current" :disabled="!writable || downloading"
                :busy="busy" @generate="ask" />
              <section v-if="current.reports.length" class="dd-card"><h2>报告版本</h2>
                <article v-for="r in current.reports" :key="r.version" class="dd-row"><strong>V{{ r.version }} · {{ r.kind === 'formal' ? '正式报告' : '草稿' }}</strong>
                  <p class="muted small">{{ r.created_at }}</p><div class="dd-actions">
                    <button v-for="(label, variant) in variants" :key="variant" class="text-button" :disabled="downloading" @click="getReport(r, variant)">{{ label }}</button>
                  </div></article><p v-if="downloadError" class="field-error" role="alert">{{ downloadError }} 请重试该版本的下载。</p></section>
            <div class="dd-page-actions"><button class="button dd-start-action" @click="openPane('review')">
              <ArrowLeft :size="16" aria-hidden="true" />返回草稿审阅</button></div>
          </div>
        </template>
      </div>
    </div>
    <CaseDialog v-if="evidence" title="证据预览" wide @close="evidence = undefined">
      <strong>{{ evidence.file_name }} · {{ evidence.locator }}</strong><p class="dd-text">{{ evidence.text }}</p>
    </CaseDialog>
    <ConfirmDialog :open="!!confirmation" :title="confirmation?.kind === 'delete' ? '永久删除案件？' : '确认生成正式报告？'"
      :confirm-label="confirmation?.kind === 'delete' ? '永久删除' : '确认生成'" :variant="confirmation?.kind === 'delete' ? 'danger' : 'default'"
      :subject="confirmation?.subject" subject-label="案件" @update:open="open => { if (!open) confirmation = undefined }" @confirm="confirm">
      <p>{{ confirmation?.kind === 'delete' ? '将永久删除案件、历史记录、原件和报告版本。' : '我已核对本次审稿字段及证据，同意以当前修订生成报告版本。' }}</p>
    </ConfirmDialog>
  </section>
</template>
