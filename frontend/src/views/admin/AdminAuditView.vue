<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listAuditEvents } from '../../api/admin'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import type { AuditEvent } from '../../features/admin/types'
import { useAdminPage } from '../../features/admin/useAdminPage'
import { formatAdminTime } from '../../features/admin/useAdminTask'

const route = useRoute()
const router = useRouter()
const fields = [
  { key: 'actor_user_id', label: '操作者 ID', max: 36 },
  { key: 'action', label: '动作', max: 64 },
  { key: 'target_type', label: '目标类型', max: 64 },
  { key: 'target_id', label: '目标 ID', max: 256 },
  { key: 'from', label: '开始时间（含时区）', max: 40 },
  { key: 'to', label: '结束时间（含时区）', max: 40 },
]
const initial = Object.fromEntries(fields.map(({ key }) => [key, String(route.query[key] ?? '')]))
const draft = ref({ ...initial })
const formError = ref('')
const form = ref<HTMLFormElement>()
const details = ref<HTMLDialogElement>()
const selected = ref<AuditEvent>()
const actionNames: Record<string, string> = {
  'agent.enabled.update': '更改智能体状态', 'users.create': '创建账号', 'users.status': '更改账号状态',
  'users.password_reset': '重置密码', 'users.roles': '分配角色', 'roles.create': '创建角色', 'roles.update': '更新角色',
  'directory.apply': '应用同步批次', 'directory.create': '同步新增账号', 'directory.update': '同步更新账号',
  'directory.disable': '同步停用账号', 'directory.conflict': '绑定目录账号',
}
const targetNames: Record<string, string> = { agent: '智能体', user: '用户', role: '角色', sync_batch: '同步批次' }
function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}
}
const changeRows = computed(() => {
  const changes = selected.value?.changes ?? {}
  const before = asRecord(changes.before)
  const after = asRecord(changes.after)
  const compared = [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .map(key => ({ key, before: before[key], after: after[key] }))
  const remaining = Object.entries(changes).filter(([key]) => key !== 'before' && key !== 'after')
    .map(([key, value]) => {
      const delta = asRecord(value)
      return 'from' in delta && 'to' in delta
        ? { key, before: delta.from, after: delta.to }
        : { key, before: undefined, after: value }
    })
  return [...compared, ...remaining]
})
function displayValue(value: unknown) {
  return value === undefined ? '—' : typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}
function showDetails(event: AuditEvent) {
  selected.value = event
  details.value?.showModal()
}
const { items, cursor, busy, error, search, load, retry } = useAdminPage(listAuditEvents, initial)

function apply(next: Record<string, string>) {
  formError.value = ''
  for (const key of ['from', 'to']) {
    const value = next[key]?.trim()
    if (value && (!/(Z|[+-]\d{2}:\d{2})$/i.test(value) || !Number.isFinite(Date.parse(value)))) {
      formError.value = '请输入包含时区的 ISO 时间。'
      form.value?.querySelector<HTMLInputElement>(`[name="${key}"]`)?.focus()
      return
    }
  }
  if (next.from && next.to && Date.parse(next.from) >= Date.parse(next.to)) {
    formError.value = '结束时间必须晚于开始时间。'
    form.value?.querySelector<HTMLInputElement>('[name="to"]')?.focus()
    return
  }
  const query = Object.fromEntries(Object.entries(next).filter(([, value]) => value.trim()))
  void router.replace({ query })
  void search(query)
}
</script>

<template>
  <section class="admin-page-stack">
    <div class="admin-heading"><div><h1>审计日志</h1><p>按操作者、动作与目标筛选，追查已生效的管理操作。</p></div></div>
    <section class="admin-panel">
      <h2>筛选条件</h2>
      <form ref="form" novalidate @submit.prevent="apply(draft)">
        <div class="admin-filter-grid">
          <label v-for="field in fields.slice(0, 4)" :key="field.key" class="admin-field">{{ field.label }}
            <input v-model="draft[field.key]" class="admin-control" :maxlength="field.max" :name="field.key"
              :placeholder="field.key === 'action' ? '例如 agent.enabled.update' : undefined" />
          </label>
        </div>
        <details class="admin-advanced" :open="Boolean(initial.from || initial.to)">
          <summary>时间范围</summary>
          <div class="admin-filter-grid">
            <label v-for="field in fields.slice(4)" :key="field.key" class="admin-field">{{ field.label }}
              <input v-model="draft[field.key]" class="admin-control" :maxlength="field.max" :name="field.key"
                placeholder="2026-01-01T00:00:00+08:00" :aria-describedby="formError ? 'audit-filter-error' : undefined" />
            </label>
          </div>
          <p v-if="formError" id="audit-filter-error" class="admin-feedback admin-feedback-error" role="alert">{{ formError }}</p>
        </details>
        <div class="admin-actions admin-filter-actions">
          <button class="button button-primary" type="submit" :disabled="busy">应用筛选</button>
          <button class="button" type="button" :disabled="busy" @click="draft = {}; apply(draft)">重置筛选</button>
        </div>
      </form>
    </section>
    <section class="admin-panel" aria-labelledby="audit-results">
      <div class="admin-section-bar"><h2 id="audit-results">操作记录</h2><span v-if="items.length" class="admin-record-note">已加载 {{ items.length }} 条</span></div>
      <div v-if="items.length" class="admin-data-wrap" role="region" aria-labelledby="audit-results" tabindex="0">
        <table class="admin-data" aria-labelledby="audit-results">
          <thead><tr><th scope="col">时间</th><th scope="col">操作者 ID</th><th scope="col">动作</th><th scope="col">目标</th><th scope="col">请求 ID</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="event in items" :key="event.event_id">
            <td><time :datetime="event.occurred_at">{{ formatAdminTime(event.occurred_at) }}</time></td>
            <td><code>{{ event.actor_user_id }}</code></td>
            <th scope="row"><span class="admin-badge" data-tone="running">{{ actionNames[event.action] ?? event.action }}</span></th>
            <td>{{ targetNames[event.target_type] ?? event.target_type }}<code class="admin-metadata">{{ event.target_id }}</code></td>
            <td><code>{{ event.request_id || '—' }}</code></td>
            <td><button class="button" type="button" @click="showDetails(event)">查看变更</button></td>
          </tr></tbody>
        </table>
      </div>
      <AdminFeedback :busy="busy" :error="error" :empty="!items.length ? '暂无符合条件的审计记录。' : ''"
        :more="Boolean(cursor)" @retry="retry" @more="load(true)" />
    </section>
    <dialog ref="details" class="profile-detail-dialog audit-detail" aria-labelledby="audit-detail-title" @close="selected = undefined">
      <div class="account-dialog-heading"><h2 id="audit-detail-title">变更详情</h2><button type="button" class="button" autofocus @click="details?.close()">关闭</button></div>
      <div v-if="selected" class="profile-detail-body">
        <dl class="admin-detail">
          <div><dt>动作</dt><dd>{{ actionNames[selected.action] ?? selected.action }}<code class="admin-metadata">{{ selected.action }}</code></dd></div>
          <div><dt>时间</dt><dd>{{ formatAdminTime(selected.occurred_at) }}</dd></div>
          <div><dt>操作者 ID</dt><dd>{{ selected.actor_user_id }}</dd></div>
          <div><dt>目标 ID</dt><dd>{{ selected.target_id }}</dd></div>
          <div><dt>请求 ID</dt><dd>{{ selected.request_id || '—' }}</dd></div>
        </dl>
        <h3>变更摘要</h3>
        <div v-if="changeRows.length" class="admin-data-wrap" role="region" aria-label="变更摘要" tabindex="0">
          <table class="admin-data">
            <thead><tr><th scope="col">字段</th><th scope="col">变更前</th><th scope="col">变更后 / 记录值</th></tr></thead>
            <tbody><tr v-for="row in changeRows" :key="row.key"><th scope="row">{{ row.key }}</th><td><pre class="admin-pre">{{ displayValue(row.before) }}</pre></td><td><pre class="admin-pre">{{ displayValue(row.after) }}</pre></td></tr></tbody>
          </table>
        </div>
        <p v-else class="admin-record-note">此事件没有变更字段。</p>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.audit-detail { width:min(650px,100%); max-width:100%; height:100dvh; max-height:100dvh; margin:0 0 0 auto; border-radius:12px 0 0 12px; }
.audit-detail .profile-detail-body { gap:16px; }
</style>
