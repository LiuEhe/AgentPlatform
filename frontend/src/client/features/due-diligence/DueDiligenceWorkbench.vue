<script setup lang="ts">
import { computed, nextTick, onDeactivated, ref, watch } from 'vue'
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
import CaseIntake from './CaseIntake.vue'
import CaseMaterials from './CaseMaterials.vue'
import CaseReview from './CaseReview.vue'
import MaterialCheckCard from './MaterialCheckCard.vue'
import CaseDialog from './CaseDialog.vue'
import { reviewChecklist, type ReviewItem } from './reviewChecklist'
import { useCases } from './useCases'
import { useCaseDownload } from './useCaseDownload'
import * as api from './api'
import { fieldLabel, loans, materialAccept, phases, statuses, variants, type Evidence, type FieldEdit, type Intake, type Report, type ReportKind, type Variant } from './types'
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
const reviewPicker = ref<HTMLInputElement>()
let reviewUploadTarget: { caseId: string; replaces?: string; typeId?: string } | undefined
const activeIssue = ref('')
const archivedFile = ref<FileView>()
const confirmation = ref<{ id: string; revision: number; kind: ReportKind | 'delete' }>()
watch(() => current.value?.id, () => {
  mobileList.value = false
  editing.value = false
  evidence.value = undefined
  activeIssue.value = ''
  reviewUploadTarget = undefined
  archivedFile.value = undefined
  confirmation.value = undefined
  if (viewport.value) viewport.value.scrollTop = 0
})
watch(() => current.value?.phase, phase => {
  pane.value = phase === 'generated' ? 'report' : phase === 'review' ? 'review' : 'materials'
})
onDeactivated(() => { confirmation.value = undefined; evidence.value = undefined; archivedFile.value = undefined; mobileList.value = false })

const checklist = computed(() => current.value ? reviewChecklist(current.value) : { uploaded: [], missing: [], fields: [], other: [] })
const reviewItems = computed(() => [...checklist.value.uploaded, ...checklist.value.missing, ...checklist.value.fields, ...checklist.value.other])
const reviewSections = computed(() => [
  { label: '已上传材料', kind: 'uploaded', items: checklist.value.uploaded },
  { label: '待补材料', kind: 'missing', items: checklist.value.missing },
  { label: '待核验字段', kind: 'fields', items: checklist.value.fields },
  { label: '其他核查', kind: 'other', items: checklist.value.other },
].filter(section => section.items.length))
const selectedIssue = computed(() => reviewItems.value.find(item => item.key === activeIssue.value) ??
  checklist.value.uploaded.find(item => item.issues.length) ?? checklist.value.fields[0] ??
  checklist.value.uploaded[0] ?? checklist.value.missing[0] ?? checklist.value.other[0])
const reviewSummary = computed(() => {
  const { uploaded, missing, fields, other } = checklist.value
  const check = uploaded.filter(item => item.issues.length).length
  return [check && `${check} 份材料需检查`, missing.length && `${missing.length} 类材料待补`,
    fields.length && `${fields.length} 个字段待核验`, other.length && `${other.length} 项其他核查`].filter(Boolean).join(' · ')
})
const relatedUploads = computed(() => {
  const typeId = selectedIssue.value?.guide?.typeId
  return typeId ? checklist.value.uploaded.filter(item => item.material?.type_id === typeId) : []
})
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
function rowState(item: ReviewItem, kind: string) {
  if (item.material) return item.issues.length ? '需检查' : statuses[item.material.status] ?? '已上传'
  if (kind === 'missing') return item.fields.length ? `${item.fields.length} 个字段缺证` : '待补'
  return '待核验'
}
function issueMessages(item: ReviewItem) {
  const relevant = item.group ? item.issues.filter(issue => !issue.field_key && (!item.guide || issue.code !== item.group)) : item.issues
  return [...new Set(relevant.map(issue => issue.message))]
}
function pickReviewFiles(item: ReviewItem, replaces?: string) {
  if (!current.value || !writable.value || !reviewPicker.value) return
  const originalType = item.material?.type_id
  const typeId = replaces ? (originalType === 'M99' ? undefined : originalType ?? undefined) : item.guide?.typeId
  reviewUploadTarget = { caseId: current.value.id, replaces, typeId }
  reviewPicker.value.multiple = !replaces
  reviewPicker.value.click()
}
function supplementController(item: ReviewItem) {
  const group = checklist.value.missing.find(entry => entry.group === 'MISSING_GOVERNANCE')
  if (group) void openIssue(group.key)
  else pickReviewFiles(item)
}
function acceptReviewFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const target = reviewUploadTarget
  reviewUploadTarget = undefined
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (writable.value && target && target.caseId === current.value?.id && files.length)
    void upload(files, target.replaces, target.typeId)
}
function downloadMaterial(item: ReviewItem) {
  const c = current.value
  const material = item.material
  if (c && material) void download(material.file_name, signal => api.original(c.id, material.id, signal))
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
        <div v-if="current?.active_run_id || progress" class="dd-notice dd-run-notice">
          <span role="status">{{ progress || '正在处理材料…' }}</span>
          <div v-if="current?.active_run_id" class="dd-actions">
            <button v-if="disconnected" class="button" type="button" :disabled="busy || loading" @click="reconnect">重连任务</button>
            <button class="button" type="button" :disabled="busy || loading" @click="cancel">
              <Square :size="16" aria-hidden="true" />停止识别
            </button>
          </div>
        </div>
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
              <strong>{{ reviewSummary || '本次核验已完成' }}</strong>
              <p class="muted small">{{ reviewSummary ? '查看已上传原件，按材料补齐证据后再核验字段。' : '可以进入报告确认。' }}</p>
            </div>
            <div v-for="(row, index) in failed" :key="index" class="dd-notice" role="alert">
              {{ row.file.name }} · {{ row.message }}
              <button class="text-button" :disabled="!writable" @click="retryUpload(row)">重试上传</button>
            </div>
            <div class="dd-review-layout">
              <nav v-if="reviewSections.length" class="dd-card dd-review-navigation" aria-label="案件核验清单">
                <section v-for="section in reviewSections" :key="section.kind" :aria-label="section.label" class="dd-review-group">
                  <h2>{{ section.label }} <small class="muted">{{ section.items.length }}</small></h2>
                  <div class="dd-review-queue">
                    <button v-for="item in section.items" :key="item.key" class="button" type="button" :aria-pressed="selectedIssue?.key === item.key"
                      :data-review-group="item.group" @click="openIssue(item.key)"><span>{{ item.title }}</span><small>{{ rowState(item, section.kind) }}</small></button>
                  </div>
                </section>
              </nav>
              <div ref="reviewDetail" class="dd-stack dd-review-detail" tabindex="-1">
                <MaterialCheckCard v-if="selectedIssue?.material" :key="selectedIssue.material.id"
                  :record="current" :material="selectedIssue.material" :issues="selectedIssue.issues"
                  :disabled="!writable" :downloading="downloading" :download-error="downloadError"
                  @download="downloadMaterial(selectedIssue)" @replace="pickReviewFiles(selectedIssue, selectedIssue.material.id)"
                  @retry="run('retry', [selectedIssue.material.id])" @manage="openPane('materials', selectedIssue.material.id)"
                  @supplement="supplementController(selectedIssue)" />
                <section v-else-if="selectedIssue" class="dd-card">
                  <h2>{{ selectedIssue.title }}</h2>
                  <p v-for="message in issueMessages(selectedIssue)" :key="message" class="muted small">{{ message }}</p>
                  <template v-if="selectedIssue.group">
                    <dl v-if="selectedIssue.guide" class="dd-guide">
                      <div><dt>建议上传</dt><dd>{{ selectedIssue.guide.documents }}</dd></div>
                      <div><dt>文件应包含</dt><dd>{{ selectedIssue.guide.contents }}</dd></div>
                      <div v-if="selectedIssue.guide.fields?.length"><dt>可覆盖字段</dt><dd>{{ selectedIssue.guide.fields.map(fieldLabel).join('、') }}</dd></div>
                    </dl>
                    <p v-if="selectedIssue.fields.length" class="muted small">当前缺少证据的字段 · {{ selectedIssue.fields.map(fieldLabel).join('、') }}</p>
                    <div class="dd-actions">
                      <button class="button button-primary" type="button" :disabled="!writable" @click="pickReviewFiles(selectedIssue)">补充材料</button>
                      <button v-for="item in relatedUploads" :key="item.key" class="text-button" type="button"
                        @click="openIssue(item.key)">检查已上传的 {{ item.title }}</button>
                    </div>
                  </template>
                </section>
                <input ref="reviewPicker" type="file" hidden :accept="materialAccept" :disabled="!writable" @change="acceptReviewFiles" />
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
