<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { getInvocation, listInvocations } from '../../api/admin'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import InvocationStatus from '../../features/admin/InvocationStatus.vue'
import { invocationEntries, type Invocation } from '../../features/admin/types'
import { formatAdminTime, useAdminTask } from '../../features/admin/useAdminTask'

const route = useRoute()
const invocation = ref<Invocation>()
const children = ref<Invocation[]>([])
const childCursor = ref<string | null>(null)
const childTask = useAdminTask()
const copyMessage = ref('')
const { busy, error, run } = useAdminTask()
const fields = computed(() => {
  const item = invocation.value
  if (!item) return []
  return [
    ['调用 ID', item.invocation_id], ['智能体 ID', item.agent_id], ['模型 ID', item.model_id], ['入口', invocationEntries[item.entry]],
    ['开始时间', formatAdminTime(item.started_at)], ['结束时间', formatAdminTime(item.finished_at)],
    ['耗时', item.duration_ms === null ? null : `${item.duration_ms} ms`], ['错误码', item.error_code],
    ['会话 ID', item.session_id], ['运行 ID', item.run_id], ['请求 ID', item.request_id], ['追踪 ID', item.trace_id],
  ]
})
function load() { void run(signal => getInvocation(String(route.params.id), signal), value => { invocation.value = value }) }
function loadChildren(more = false) {
  void childTask.run(signal => listInvocations({ parent_invocation_id: String(route.params.id) },
    more ? childCursor.value ?? undefined : undefined, signal), page => {
    children.value = more ? [...children.value, ...page.items] : page.items
    childCursor.value = page.next_cursor
  })
}
async function copy(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    copyMessage.value = '已复制。'
  } catch {
    copyMessage.value = '无法自动复制，请选择并复制下方标识。'
  }
}
onMounted(() => { load(); loadChildren() })
</script>

<template>
  <section>
    <RouterLink class="admin-back" :to="{ name: 'admin-invocations', query: route.query }">返回调用记录</RouterLink>
    <div class="admin-heading"><div><h1>调用详情</h1><p v-if="invocation">{{ invocation.agent_id }} · {{ invocationEntries[invocation.entry] }}</p></div><InvocationStatus v-if="invocation" :status="invocation.status" /></div>
    <div class="admin-panel">
      <AdminFeedback :busy="busy" :error="error" @retry="load" />
      <div v-if="invocation" class="admin-section-bar">
        <h2>运行信息与关联标识</h2>
        <div class="admin-actions">
        <button class="button" type="button" @click="copy(invocation.invocation_id)">复制调用 ID</button>
        <button v-if="invocation.request_id" class="button" type="button" @click="copy(invocation.request_id)">复制请求 ID</button>
        <p v-if="copyMessage" role="status">{{ copyMessage }}</p>
        </div>
      </div>
      <dl v-if="invocation" class="admin-detail">
        <div v-for="[label, value] in fields" :key="label!"><dt>{{ label }}</dt><dd>{{ value || '—' }}</dd></div>
        <div><dt>上级调用</dt><dd><RouterLink v-if="invocation.parent_invocation_id" class="admin-inline-link" :to="{ name: 'admin-invocation', params: { id: invocation.parent_invocation_id }, query: route.query }">{{ invocation.parent_invocation_id }}</RouterLink><template v-else>—</template></dd></div>
      </dl>
    </div>
    <section v-if="invocation" class="admin-panel">
      <h2>子调用</h2>
      <ul class="admin-records">
        <li v-for="child in children" :key="child.invocation_id" class="admin-record">
          <RouterLink :to="{ name: 'admin-invocation', params: { id: child.invocation_id }, query: route.query }">{{ child.agent_id }} · {{ child.invocation_id }}</RouterLink>
          <InvocationStatus :status="child.status" />
        </li>
      </ul>
      <AdminFeedback :busy="childTask.busy.value" :error="childTask.error.value" :empty="!children.length ? '暂无子调用。' : ''"
        :more="Boolean(childCursor)" @retry="loadChildren()" @more="loadChildren(true)" />
    </section>
  </section>
</template>
