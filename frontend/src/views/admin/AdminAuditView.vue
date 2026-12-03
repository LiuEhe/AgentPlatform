<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listAuditEvents } from '../../api/admin'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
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
  <section>
    <div class="admin-heading"><div><h1>操作审计</h1><p>查看生效的管理操作、请求标识和变更摘要。</p></div></div>
    <div class="admin-panel">
      <form ref="form" novalidate @submit.prevent="apply(draft)">
        <div class="admin-toolbar">
          <label v-for="field in fields" :key="field.key" class="admin-field">{{ field.label }}
            <input v-model="draft[field.key]" class="admin-control" :maxlength="field.max" :name="field.key"
              :placeholder="['from','to'].includes(field.key) ? '2026-01-01T00:00:00+08:00' : undefined"
              :aria-describedby="formError ? 'audit-filter-error' : undefined" />
          </label>
        </div>
        <p v-if="formError" id="audit-filter-error" class="admin-feedback admin-feedback-error" role="alert">{{ formError }}</p>
        <div class="admin-actions admin-filter-actions">
          <button class="button button-primary" type="submit" :disabled="busy">筛选</button>
          <button class="button" type="button" :disabled="busy" @click="draft = {}; apply(draft)">清空</button>
        </div>
      </form>
      <ul class="admin-records">
        <li v-for="event in items" :key="event.event_id" class="admin-record">
          <div class="admin-record-main">
            <strong>{{ event.action }}</strong><p class="admin-record-note">{{ event.target_type }} · {{ event.target_id }}</p>
            <p class="admin-record-note">操作者 {{ event.actor_user_id }}<template v-if="event.request_id"> · 请求 {{ event.request_id }}</template></p>
            <details><summary>变更摘要</summary><pre class="admin-pre">{{ JSON.stringify(event.changes, null, 2) }}</pre></details>
          </div>
          <time :datetime="event.occurred_at">{{ formatAdminTime(event.occurred_at) }}</time>
        </li>
      </ul>
      <AdminFeedback :busy="busy" :error="error" :empty="!items.length ? '暂无符合条件的审计记录。' : ''"
        :more="Boolean(cursor)" @retry="retry" @more="load(true)" />
    </div>
  </section>
</template>
