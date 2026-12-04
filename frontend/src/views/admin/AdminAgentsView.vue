<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Bot } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import { listAdminAgents, setAgentEnabled } from '../../api/admin'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import { hasPermission } from '../../features/admin/permissions'
import type { AdminAgent } from '../../features/admin/types'
import { formatAdminTime, useAdminTask } from '../../features/admin/useAdminTask'
import { useAuth } from '../../features/auth/useAuth'

const auth = useAuth()
const canManage = computed(() => hasPermission(auth.permissions.value, 'agents.manage'))
const canAudit = computed(() => hasPermission(auth.permissions.value, 'audit.read'))
const canMonitor = computed(() => hasPermission(auth.permissions.value, 'monitoring.read'))
const agents = ref<AdminAgent[]>([])
const enabledCount = computed(() => agents.value.filter(agent => agent.enabled).length)
const target = ref<AdminAgent>()
const message = ref('')
const { busy, error, run } = useAdminTask()
const mutation = useAdminTask()
const impacts: Record<string, string> = {
  institution_review: '独立审核和会话中新发起的制度审核调用',
  conversation_assistant: '会话助手中新提交的请求',
  due_diligence: '尽职调查工作区中新提交的请求',
  anti_money_laundering: '反洗钱工作区中新提交的请求',
}
function load() {
  void run(listAdminAgents, value => { agents.value = value })
}
async function change() {
  const current = target.value
  if (!current || !canManage.value) return
  await mutation.run(signal => setAgentEnabled(current.agent_id, !current.enabled, signal), value => {
    agents.value = agents.value.map(item => item.agent_id === value.agent_id ? value : item)
    message.value = value.enabled ? '智能体已启用。' : '智能体已停用。'
  })
  if (mutation.error.value) load()
  target.value = undefined
}
onMounted(load)
</script>

<template>
  <section>
    <div class="admin-heading">
      <div><h1>智能体管理</h1><p>查看部署注册和平台启停状态。</p></div>
      <button class="button" type="button" :disabled="busy || mutation.busy.value" @click="load">刷新</button>
    </div>
    <p v-if="message" class="admin-feedback" role="status">{{ message }}</p>
    <p v-if="mutation.error.value" class="admin-feedback admin-feedback-error" role="alert">{{ mutation.error.value }}</p>
    <div v-if="agents.length" class="admin-page-stack">
      <ul class="admin-tag-list" aria-label="智能体状态汇总">
        <li class="admin-badge">全部 {{ agents.length }}</li>
        <li class="admin-badge" data-tone="success">已启用 {{ enabledCount }}</li>
        <li class="admin-badge">已停用 {{ agents.length - enabledCount }}</li>
      </ul>
      <ul class="admin-card-grid">
        <li v-for="agent in agents" :key="agent.agent_id" class="admin-panel">
          <div class="admin-card-heading">
            <span class="admin-card-icon"><Bot :size="21" aria-hidden="true" /></span>
            <div><h2>{{ agent.name }}</h2><code class="admin-metadata">{{ agent.agent_id }}</code></div>
          </div>
          <p class="admin-record-note">{{ agent.description }}</p>
          <dl class="admin-card-facts">
            <div><dt>部署注册</dt><dd><span class="admin-badge" :data-tone="agent.registered ? 'running' : undefined">{{ agent.registered === null ? '运行时未就绪' : agent.registered ? '已注册' : '未注册' }}</span></dd></div>
            <div><dt>平台状态</dt><dd><span class="admin-badge" :data-tone="agent.enabled ? 'success' : undefined">{{ agent.enabled ? '已启用' : '已停用' }}</span></dd></div>
          </dl>
          <p class="admin-metadata">更新于 <time :datetime="agent.updated_at">{{ formatAdminTime(agent.updated_at) }}</time></p>
          <div v-if="canMonitor || canAudit || canManage" class="admin-card-footer">
            <div v-if="canMonitor || canAudit" class="admin-actions">
              <RouterLink v-if="canMonitor" class="admin-inline-link" :to="{ name: 'admin-invocations', query: { agent_id: agent.agent_id } }">调用记录</RouterLink>
              <RouterLink v-if="canAudit" class="admin-inline-link" :to="{ name: 'admin-audit', query: { target_type: 'agent', target_id: agent.agent_id } }">审计日志</RouterLink>
            </div>
            <button v-if="canManage" type="button" class="button" :class="{ 'button-primary': !agent.enabled }" :disabled="busy || mutation.busy.value"
              :aria-label="(agent.enabled ? '停用' : '启用') + agent.name" @click="target = agent; message = ''">{{ agent.enabled ? '停用' : '启用' }}</button>
          </div>
        </li>
      </ul>
    </div>
    <AdminFeedback :busy="busy" :error="error" :empty="!agents.length ? '暂无智能体。' : ''" @retry="load" />
    <ConfirmDialog :open="Boolean(target)" :title="target?.enabled ? '停用智能体？' : '启用智能体？'"
      :subject="target?.name" subject-label="智能体" :variant="target?.enabled ? 'danger' : 'default'"
      :confirm-label="target?.enabled ? '停用' : '启用'" :busy="mutation.busy.value"
      @update:open="open => { if (!open) target = undefined }" @confirm="change">
      <p v-if="target?.enabled">停用后将阻止{{ impacts[target.agent_id] || '此智能体的新调用' }}。已经开始的调用继续处理，历史和已有报告仍可打开。</p>
      <p v-else>启用后，可以新发起调用。</p>
    </ConfirmDialog>
  </section>
</template>
