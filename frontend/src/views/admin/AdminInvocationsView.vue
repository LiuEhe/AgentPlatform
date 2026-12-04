<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { listInvocations } from '../../api/admin'
import AdminChoice from '../../features/admin/AdminChoice.vue'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import InvocationStatus from '../../features/admin/InvocationStatus.vue'
import { invocationEntries, invocationStatuses } from '../../features/admin/types'
import { useAdminPage } from '../../features/admin/useAdminPage'
import { formatAdminTime } from '../../features/admin/useAdminTask'

const route = useRoute()
const router = useRouter()
const all = (labels: Record<string, string>) => [{ value: '', label: '全部' }, ...Object.entries(labels).map(([value, label]) => ({ value, label }))]
const metadataFields = [
  { key: 'invocation_id', label: '调用 ID', maxlength: 36 }, { key: 'request_id', label: '请求 ID', maxlength: 128 },
  { key: 'trace_id', label: '追踪 ID', maxlength: 128 }, { key: 'session_id', label: '会话 ID', maxlength: 36 },
  { key: 'run_id', label: '运行 ID', maxlength: 36 }, { key: 'error_code', label: '错误码', maxlength: 128 },
  { key: 'parent_invocation_id', label: '父调用 ID', maxlength: 36 },
]
const initial = Object.fromEntries(['agent_id', 'model_id', 'status', 'entry', 'from', 'to', ...metadataFields.map(field => field.key)]
  .map(key => [key, typeof route.query[key] === 'string' ? route.query[key] : ''])) as Record<string, string>
const draft = ref({ ...initial })
const dateError = ref('')
const fromInput = ref<HTMLInputElement>()
const toInput = ref<HTMLInputElement>()
const { busy, error, items, cursor, search, load, retry } = useAdminPage(listInvocations, initial)

function apply() {
  const from = draft.value.from?.trim()
  const to = draft.value.to?.trim()
  dateError.value = ''
  for (const value of [from, to]) {
    if (value && (!/(Z|[+-]\d{2}:\d{2})$/i.test(value) || !Number.isFinite(Date.parse(value)))) {
      dateError.value = '请输入包含时区的 ISO 时间。'
      ;(value === from ? fromInput : toInput).value?.focus()
      return
    }
  }
  if (from && to && Date.parse(from) >= Date.parse(to)) {
    dateError.value = '结束时间必须晚于开始时间。'
    toInput.value?.focus()
    return
  }
  const query = Object.fromEntries(Object.entries(draft.value).filter(([, value]) => value.trim()))
  void router.replace({ query })
  void search(query)
}
</script>

<template>
  <section class="admin-page-stack">
    <div class="admin-heading"><div><h1>调用记录</h1><p>通过智能体、调用状态和关联标识定位运行记录。</p></div></div>
    <section class="admin-panel" aria-labelledby="invocation-filters">
      <h2 id="invocation-filters">筛选条件</h2>
      <form novalidate @submit.prevent="apply">
        <div class="admin-filter-grid">
          <label class="admin-field">智能体 ID<input v-model="draft.agent_id" class="admin-control" maxlength="64" placeholder="输入智能体 ID" /></label>
          <label class="admin-field">模型 ID<input v-model="draft.model_id" class="admin-control" maxlength="64" placeholder="输入模型 ID" /></label>
          <AdminChoice v-model="draft.status" label="状态" :options="all(invocationStatuses)" />
          <AdminChoice v-model="draft.entry" label="入口" :options="all(invocationEntries)" />
        </div>
        <details class="admin-advanced" :open="Boolean(initial.from || initial.to || metadataFields.some(field => initial[field.key]))">
          <summary>时间与关联标识</summary>
          <div class="admin-filter-grid">
            <label class="admin-field">开始时间<input ref="fromInput" v-model="draft.from" class="admin-control" placeholder="2026-01-01T00:00:00+08:00" aria-describedby="invocation-time-feedback" :aria-invalid="Boolean(dateError)" /></label>
            <label class="admin-field">结束时间<input ref="toInput" v-model="draft.to" class="admin-control" placeholder="2026-01-02T00:00:00+08:00" aria-describedby="invocation-time-feedback" :aria-invalid="Boolean(dateError)" /></label>
          </div>
          <p v-if="dateError" id="invocation-time-feedback" class="admin-feedback admin-feedback-error" role="alert">{{ dateError }}</p>
          <div class="admin-filter-grid"><label v-for="field in metadataFields" :key="field.key" class="admin-field">{{ field.label }}<input v-model="draft[field.key]" class="admin-control" :maxlength="field.maxlength" /></label></div>
        </details>
        <div class="admin-actions admin-filter-actions"><button type="submit" class="button button-primary" :disabled="busy">应用筛选</button><button type="button" class="button" :disabled="busy" @click="draft = {}; apply()">重置筛选</button></div>
      </form>
    </section>
    <section class="admin-panel" aria-labelledby="invocation-results">
      <div class="admin-section-bar"><h2 id="invocation-results">调用列表</h2><span v-if="items.length" class="admin-record-note">已加载 {{ items.length }} 条</span></div>
      <div v-if="items.length" class="admin-data-wrap" role="region" aria-labelledby="invocation-results" tabindex="0">
        <table class="admin-data" aria-labelledby="invocation-results">
          <thead><tr><th scope="col">智能体 / 模型</th><th scope="col">状态</th><th scope="col">入口</th><th scope="col">开始时间</th><th scope="col">耗时</th><th scope="col">错误码</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr v-for="item in items" :key="item.invocation_id">
              <th scope="row">{{ item.agent_id }}<span class="admin-metadata">{{ item.model_id || '未记录模型' }}</span></th>
              <td><InvocationStatus :status="item.status" /></td>
              <td>{{ invocationEntries[item.entry] }}</td>
              <td><time :datetime="item.started_at">{{ formatAdminTime(item.started_at) }}</time></td>
              <td>{{ item.duration_ms === null ? '—' : `${item.duration_ms} ms` }}</td>
              <td><code v-if="item.error_code">{{ item.error_code }}</code><template v-else>—</template></td>
              <td><RouterLink class="admin-inline-link" :aria-label="'查看调用 ' + item.invocation_id"
                :to="{ name: 'admin-invocation', params: { id: item.invocation_id }, query: route.query }">查看详情</RouterLink></td>
            </tr>
          </tbody>
        </table>
      </div>
      <AdminFeedback :busy="busy" :error="error" :empty="!items.length ? '没有符合条件的调用。' : ''" :more="Boolean(cursor)" @retry="retry" @more="load(true)" />
    </section>
  </section>
</template>
