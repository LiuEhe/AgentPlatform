import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue'
import { ApiError, apiRequest } from '../../../shared/http/client'
import { useAuth, waitForVerifiedOwner } from '../../../shared/identity/useAuth'
import { cancelSessionRun, getSessionRun } from '../../api/conversations'
import { createConversationStream } from '../conversation-assistant/conversationStream'
import { createConversationDeletions } from '../conversation-assistant/conversationDeletions'
import { isTerminal, type RunView } from '../conversation-assistant/types'
import * as api from './api'
import { errorMessage, materialError, type CaseView, type FailedUpload, type Intake, type Report, type ReportKind } from './types'

const STATUS_CHECK_DELAY = 3000

export function useCases(agentDisabled: () => boolean) {
  const auth = useAuth()
  const workspaceEpoch = auth.epoch.value
  let owner = auth.capture()
  const cases = ref<CaseView[]>([])
  const current = ref<CaseView | null>(null)
  const next = ref<string | null>(null)
  const loading = ref(false)
  const busy = ref(false)
  const stale = ref(false)
  const error = ref('')
  const progress = ref('')
  const modelId = ref('')
  const disconnected = ref(false)
  const failed = ref<FailedUpload[]>([])
  const idempotency = new Map<string, string>()
  function captureOwner() {
    if (auth.epoch.value !== workspaceEpoch) return null
    return owner ??= auth.capture()
  }
  const verifyOwner = (signal: AbortSignal) => waitForVerifiedOwner(auth, captureOwner(), signal)
  const stream = createConversationStream(verifyOwner)
  let controller = new AbortController()
  let stopStatusCheck: (() => void) | undefined
  let completingRun: string | undefined
  let started = false
  let active = false
  const writable = computed(() => auth.phase.value === 'authenticated' && !agentDisabled() && !busy.value &&
    !loading.value && !stale.value && !current.value?.active_run_id && current.value?.phase !== 'archived' && !deletions.deleting.value)

  function stored(key: string, value?: string | null) {
    const authenticated = captureOwner()
    if (!authenticated) return null
    const full = key + ':' + authenticated.userId + ':due_diligence'
    try {
      if (value === undefined) return sessionStorage.getItem(full)
      if (value === null) sessionStorage.removeItem(full)
      else sessionStorage.setItem(full, value)
    } catch { /* The workspace also works with browser storage disabled. */ }
    return null
  }
  const deletions = createConversationDeletions({
    canDelete: () => active && !busy.value && !loading.value && !deletions.deleting.value && auth.phase.value === 'authenticated',
    readPending: () => stored('agent-platform-session-deletions'),
    writePending: value => { stored('agent-platform-session-deletions', value) },
    remove: (id, signal) => apiRequest<void>('/api/v1/sessions/' + encodeURIComponent(id) + '?agent_id=due_diligence', { method: 'DELETE', signal }),
    async onRemoved(id, resume) {
      cases.value = cases.value.filter(c => c.id !== id)
      if (current.value?.id === id) {
        resetView()
        current.value = null
        stored('agent-platform-session', null)
        if (resume && cases.value[0]) await select(cases.value[0].id)
      }
    },
  })
  function stopObservation() {
    stream.close()
    stopStatusCheck?.()
    stopStatusCheck = undefined
  }
  function resetView() {
    controller.abort()
    controller = new AbortController()
    stopObservation()
    completingRun = undefined
    error.value = ''
    progress.value = ''
    disconnected.value = false
    stale.value = false
    failed.value = []
    busy.value = false
    loading.value = false
  }
  function accept(c: CaseView) {
    current.value = c
    const i = cases.value.findIndex(old => old.id === c.id)
    if (i < 0) cases.value.unshift(c)
    else cases.value[i] = c
    stored('agent-platform-session', c.id)
    stale.value = false
  }
  function handleError(reason: unknown) {
    error.value = errorMessage(reason)
    if (reason instanceof ApiError && reason.status === 409) stale.value = true
  }
  async function reload(id = current.value?.id, signal = controller.signal) {
    if (!id) return
    try {
      const c = await api.getCase(id, signal)
      if (!signal.aborted) {
        accept(c)
        if (c.active_run_id) observe(c.id, c.active_run_id)
      }
    } catch (reason) {
      if (!signal.aborted) { stale.value = true; handleError(reason) }
    }
  }
  async function refresh() {
    if (busy.value || loading.value) return
    if (!current.value) { await loadList(); return }
    const signal = controller.signal
    loading.value = true
    error.value = ''
    await reload(current.value.id, signal)
    if (!signal.aborted) loading.value = false
  }
  function observe(id: string, runId: string) {
    const signal = controller.signal
    stopObservation()
    disconnected.value = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let checking = false
    let eventVersion = 0
    const isCurrent = () => stopStatusCheck === stop && active && !signal.aborted &&
      current.value?.id === id && current.value?.active_run_id === runId
    function stop() { clearTimeout(timer) }
    stopStatusCheck = stop
    function scheduleCheck() {
      clearTimeout(timer)
      if (isCurrent() && !checking) timer = setTimeout(checkStatus, STATUS_CHECK_DELAY)
    }
    async function checkStatus() {
      if (!isCurrent()) return
      checking = true
      const version = eventVersion
      try {
        if (auth.phase.value !== 'authenticated' || !await verifyOwner(signal) || !isCurrent()) return
        const run = await getSessionRun(id, runId, signal)
        if (isCurrent() && (version === eventVersion || isTerminal(run.status))) await handleRun(id, run, signal)
      } catch (reason) {
        if (isCurrent() && version === eventVersion) {
          disconnected.value = true
          error.value = errorMessage(reason)
        }
      } finally {
        checking = false
        scheduleCheck()
      }
    }
    scheduleCheck()
    stream.open(id, runId, {
      signal, isCurrent,
      onReconnecting: reconnecting => {
        if (reconnecting && !progress.value.startsWith('已处理 ')) progress.value = '正在重连识别任务…'
      },
      onDisconnected: reason => { disconnected.value = true; error.value = errorMessage(reason) },
      onEvent: event => {
        if (event.event === 'delta') return
        eventVersion += 1
        if (disconnected.value) { disconnected.value = false; error.value = '' }
        scheduleCheck()
        void handleRun(id, event.run, signal)
      },
    })
  }
  async function handleRun(id: string, run: RunView, signal: AbortSignal) {
    if (signal.aborted || current.value?.id !== id || current.value.active_run_id !== run.run_id || completingRun === run.run_id) return
    if (!isTerminal(run.status)) {
      progress.value = run.status === 'queued' ? '已提交，等待开始识别…' :
        run.stage && run.stage !== '等待处理' ? run.stage : '正在准备识别材料…'
      return
    }

    completingRun = run.run_id
    stopObservation()
    disconnected.value = false
    loading.value = true
    progress.value = '正在读取识别结果…'
    error.value = run.error?.message ?? ''
    try {
      if (!await verifyOwner(signal) || signal.aborted) return
      await reload(id, signal)
      if (!signal.aborted) progress.value = run.status === 'cancelled' ? '任务已停止。' : ''
    } finally {
      if (!signal.aborted) {
        completingRun = undefined
        loading.value = false
      }
    }
  }
  async function select(id: string) {
    if (busy.value) return
    resetView()
    current.value = null
    loading.value = true
    const signal = controller.signal
    await reload(id, signal)
    if (!signal.aborted) loading.value = false
  }
  async function loadList(more = false) {
    if (loading.value || !active || (more && !next.value)) return
    const signal = controller.signal
    loading.value = true
    error.value = ''
    try {
      const response = await api.listCases(more ? next.value : null, signal)
      if (signal.aborted) return
      cases.value = more ? [...new Map([...cases.value, ...response.cases].map(c => [c.id, c])).values()] : response.cases
      next.value = response.next_cursor
      if (!more) {
        const id = current.value?.id ?? stored('agent-platform-session') ?? cases.value[0]?.id
        if (id) await reload(id, signal)
      }
    } catch (reason) { if (!signal.aborted) handleError(reason) }
    finally { if (!signal.aborted) loading.value = false }
  }
  function newCase() {
    if (!writable.value && (busy.value || loading.value || agentDisabled() || deletions.deleting.value)) return
    resetView()
    current.value = null
    stored('agent-platform-session', null)
  }
  function requestId(key: string) {
    const id = idempotency.get(key) ?? crypto.randomUUID()
    idempotency.set(key, id)
    return id
  }
  async function write(task: (signal: AbortSignal) => Promise<void>) {
    if (!writable.value) return false
    const signal = controller.signal
    busy.value = true
    error.value = ''
    try { await task(signal); return !signal.aborted && !stale.value }
    catch (reason) { if (!signal.aborted) handleError(reason); return false }
    finally { if (!signal.aborted) busy.value = false }
  }
  function save(intake: Intake) {
    const c = current.value
    return write(async signal => {
      const key = 'create:' + JSON.stringify(intake)
      const updated = c ? await api.updateCase(c, intake, signal) : await api.createCase(intake, requestId(key), signal)
      if (!signal.aborted) { idempotency.delete(key); accept(updated) }
    })
  }
  function update(task: (c: CaseView, signal: AbortSignal) => Promise<unknown>) {
    const c = current.value
    if (!c) return
    return write(async signal => {
      await task(c, signal)
      if (!signal.aborted) await reload(c.id, signal)
    })
  }
  async function upload(files: File[], replaces?: string, typeId?: string) {
    const c = current.value
    if (!c) return
    await write(async signal => {
      for (const [i, file] of files.entries()) {
        if (signal.aborted) return
        progress.value = '上传 ' + (i+1) + ' / ' + files.length + ' · ' + file.name
        try {
          const problem = materialError(file)
          if (problem) throw Error(problem)
          await api.uploadMaterial(c.id, file, replaces, signal, typeId)
        } catch (reason) {
          if (!signal.aborted) failed.value.push({ file, replaces, typeId, message: errorMessage(reason) })
        }
      }
      if (!signal.aborted) { progress.value = ''; await reload(c.id, signal) }
    })
  }
  async function retryUpload(item: FailedUpload) {
    if (!writable.value) return
    failed.value = failed.value.filter(row => row !== item)
    await upload([item.file], item.replaces, item.typeId)
  }
  function run(action: api.Action, ids: string[] = []) {
    const c = current.value
    if (!c) return
    return write(async signal => {
      const key = JSON.stringify([c.id, c.revision, action, ids, modelId.value])
      const result = await api.runCase(c, action, ids, requestId(key), signal, modelId.value || undefined)
      if (signal.aborted) return
      idempotency.delete(key)
      accept({ ...c, phase: 'processing', active_run_id: result.run_id })
      await handleRun(c.id, result, signal)
      if (!isTerminal(result.status) && !signal.aborted) observe(c.id, result.run_id)
    })
  }
  async function cancel() {
    const c = current.value
    if (!c?.active_run_id || busy.value || loading.value) return
    const signal = controller.signal
    busy.value = true
    try { await handleRun(c.id, await cancelSessionRun(c.id, c.active_run_id), signal) }
    catch (reason) { if (!signal.aborted) handleError(reason) }
    finally { if (!signal.aborted) busy.value = false }
  }
  async function report(kind: ReportKind): Promise<Report | undefined> {
    const c = current.value
    if (!c) return
    let created: Report | undefined
    await write(async signal => {
      const key = JSON.stringify([c.id, c.revision, 'report', kind])
      const result = await api.confirmReport(c, kind, requestId(key), signal)
      if (signal.aborted) return
      idempotency.delete(key)
      await reload(c.id, signal)
      if (!signal.aborted) created = result
    })
    return created
  }
  function resume() {
    if (active) return
    active = true
    started = true
    deletions.resume()
    void loadList()
  }
  function suspend() {
    if (!started) return
    active = false
    resetView()
    deletions.suspend()
  }
  const unregister = auth.registerCleanup(() => {
    suspend()
    current.value = null
    cases.value = []
    next.value = null
    idempotency.clear()
    deletions.clear()
  })
  onMounted(resume)
  onActivated(resume)
  onDeactivated(suspend)
  onBeforeUnmount(() => { suspend(); unregister() })
  return { cases, current, next, modelId, busy, loading, stale, error, progress, disconnected, failed, writable, deletions,
    loadList, select, refresh, newCase, save, update, upload, retryUpload, run, cancel, report,
    reconnect: () => { const c = current.value; if (c?.active_run_id) observe(c.id, c.active_run_id) } }
}
