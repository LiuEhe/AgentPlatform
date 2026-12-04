<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { getOverview, listInvocations } from '../../api/admin'
import AdminChoice from '../../features/admin/AdminChoice.vue'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import AdminOverviewDashboard from '../../features/admin/AdminOverviewDashboard.vue'
import { invocationStatuses, type Invocation, type InvocationStatus, type MonitoringOverview } from '../../features/admin/types'
import { formatAdminTime, useAdminTask } from '../../features/admin/useAdminTask'

const { busy, error, run } = useAdminTask()
const period = ref('24')
const view = ref<'summary' | 'dashboard'>('dashboard')
const options = [{ value: '24', label: '最近 24 小时' }, { value: '168', label: '最近 7 天' }, { value: '720', label: '最近 30 天' }]
const overview = ref<MonitoringOverview>()
const recent = ref<Invocation[]>([])
const filters = ref<Record<string, string>>({})
const statuses = Object.entries(invocationStatuses) as [InvocationStatus, string][]
const successRate = computed(() => overview.value?.success_rate == null ? '—'
  : new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 1 }).format(overview.value.success_rate))
const p95 = computed(() => {
  const ms = overview.value?.p95_duration_ms
  if (ms == null) return '—'
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms} ms`
})
function load(nextPeriod = period.value) {
  if (busy.value) return
  period.value = nextPeriod
  const now = Date.now()
  const range = { from: new Date(now - Number(nextPeriod) * 3_600_000).toISOString(), to: new Date(now).toISOString() }
  void run(signal => Promise.all([
    getOverview(range, signal), listInvocations({ ...range, status: 'failed' }, undefined, signal),
  ]), ([value, failures]) => {
    filters.value = range
    overview.value = value
    recent.value = failures.items.slice(0, 5)
  })
}
onMounted(() => load())
</script>

<template>
  <section>
    <div class="admin-heading">
      <div><h1>运行概览</h1><p>查看智能体的调用状态、耗时和错误分布。</p></div>
      <RouterLink class="button" :to="{ name: 'admin-invocations', query: filters }">查看调用记录</RouterLink>
    </div>
    <div class="overview-controls">
      <div class="overview-period">
        <AdminChoice label="统计时段" :model-value="period" :options="options" :disabled="busy" @update:model-value="load" />
        <button type="button" class="button" :disabled="busy" @click="load()">刷新</button>
      </div>
      <div class="overview-view-switch" role="group" aria-label="概览视图">
        <button type="button" class="button" :aria-pressed="view === 'dashboard'" @click="view = 'dashboard'">仪表盘</button>
        <button type="button" class="button" :aria-pressed="view === 'summary'" @click="view = 'summary'">摘要</button>
      </div>
    </div>
    <AdminFeedback :busy="busy" :error="error" @retry="load()" />
    <template v-if="overview">
      <div class="admin-metrics" aria-label="核心指标" :class="{ 'overview-dashboard-metrics': view === 'dashboard' }">
        <div class="admin-metric"><span>总调用</span><strong>{{ overview.total }}</strong><small>主调用 {{ overview.root_count }} · 子调用 {{ overview.child_count }}</small></div>
        <div class="admin-metric"><span>成功率</span><strong>{{ successRate }}</strong></div>
        <div class="admin-metric"><span>P95 耗时</span><strong>{{ p95 }}</strong></div>
        <RouterLink v-if="view === 'dashboard'" class="admin-metric" data-tone="danger"
          :to="{ name: 'admin-invocations', query: { ...filters, status: 'failed' } }">
          <span>失败调用</span><strong>{{ overview.failed }}</strong><small>查看所选时段的失败记录</small>
        </RouterLink>
      </div>
      <AdminOverviewDashboard v-if="view === 'dashboard'" :overview="overview" :filters="filters" :success-rate="successRate" />
      <template v-else>
      <section class="admin-panel">
        <h2>调用状态</h2>
        <div class="admin-metrics admin-status-metrics">
          <RouterLink v-for="[status, label] in statuses" :key="status" class="admin-metric" :data-tone="status === 'failed' ? 'danger' : undefined" :to="{ name: 'admin-invocations', query: { ...filters, status } }"><span>{{ label }}</span><strong>{{ overview[status] }}</strong></RouterLink>
        </div>
      </section>
      <section class="admin-panel">
        <h2>错误分布</h2>
        <ul v-if="overview.errors.length" class="admin-records"><li v-for="item in overview.errors" :key="item.error_code" class="admin-record">
          <RouterLink :to="{ name: 'admin-invocations', query: { ...filters, error_code: item.error_code } }">{{ item.error_code }}</RouterLink><strong>{{ item.count }}</strong>
        </li></ul>
        <p v-else class="admin-feedback">所选时段暂无错误记录。</p>
      </section>
      </template>
      <component :is="view === 'dashboard' ? 'details' : 'section'" v-if="overview.timeline.length" class="admin-panel">
        <summary v-if="view === 'dashboard'" class="overview-trend-toggle">查看趋势数据</summary>
        <h2 v-else>调用趋势</h2>
        <div class="auth-table-wrap"><table class="auth-table">
          <thead><tr><th scope="col">时段</th><th scope="col">成功</th><th scope="col">失败</th><th scope="col">取消</th><th scope="col">中断</th></tr></thead>
          <tbody><tr v-for="bucket in overview.timeline" :key="bucket.started_at">
            <th scope="row">{{ formatAdminTime(bucket.started_at) }}</th><td>{{ bucket.succeeded }}</td><td>{{ bucket.failed }}</td><td>{{ bucket.cancelled }}</td><td>{{ bucket.interrupted }}</td>
          </tr></tbody>
        </table></div>
      </component>
      <section class="admin-panel">
        <h2>最近失败</h2>
        <ul v-if="recent.length" class="admin-records">
          <li v-for="item in recent" :key="item.invocation_id" class="admin-record">
            <RouterLink :to="{ name: 'admin-invocation', params: { id: item.invocation_id }, query: { ...filters, status: 'failed' } }">{{ item.agent_id }} · {{ item.error_code || '运行失败' }}</RouterLink>
            <time :datetime="item.started_at">{{ formatAdminTime(item.started_at) }}</time>
          </li>
        </ul>
        <p v-else class="admin-feedback">所选时段暂无失败调用。</p>
      </section>
      <p class="admin-feedback">Langfuse 观测{{ overview.observer_configured ? '已配置' : '未配置' }}。</p>
    </template>
  </section>
</template>

<style scoped>
.overview-controls { display:flex; align-items:end; justify-content:space-between; flex-wrap:wrap; gap:12px; margin-bottom:16px; }
.overview-period { display:flex; align-items:end; gap:10px; }
.overview-period .admin-field { flex:0 1 164px; }
.overview-view-switch { display:flex; gap:3px; padding:3px; border:1px solid var(--border); border-radius:10px; background:var(--surface); }
.overview-view-switch .button { min-height:38px; border-color:transparent; background:transparent; }
.overview-view-switch [aria-pressed='true'] { background:var(--accent-soft); color:var(--accent-ink); font-weight:700; }
.overview-dashboard-metrics { grid-template-columns:repeat(4,minmax(0,1fr)); }
.overview-trend-toggle { cursor:pointer; color:var(--accent-ink); }
details[open] > .overview-trend-toggle { margin-bottom:12px; }
@media (max-width:720px) { .overview-dashboard-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); } }
</style>
