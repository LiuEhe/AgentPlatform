<script setup lang="ts">
import { computed, ref, watch, watchEffect } from 'vue'
import { RouterLink } from 'vue-router'
import { invocationStatuses, type InvocationStatus, type MonitoringOverview } from './types'

const props = defineProps<{
  overview: MonitoringOverview
  filters: Record<string, string>
  successRate: string
}>()

const colors: Record<InvocationStatus, string> = {
  succeeded: '--success',
  failed: '--error',
  running: '--accent',
  cancelled: '--muted',
  interrupted: '--border-hover',
}
const statuses = (Object.keys(colors) as InvocationStatus[]).map(status => ({
  status, label: invocationStatuses[status], color: `var(${colors[status]})`,
}))
const ring = computed(() => {
  const total = props.overview.total
  if (!total) return 'var(--border)'
  let offset = 0
  const segments = statuses.flatMap(({ status, color }) => {
    const count = props.overview[status]
    if (!count) return []
    const start = offset
    offset += count
    return [`${color} ${start / total}turn ${offset / total}turn`]
  })
  return segments.length ? `conic-gradient(${segments.join(',')})` : 'var(--border)'
})
const largestError = computed(() => Math.max(1, ...props.overview.errors.map(item => item.count)))

const chart = ref<HTMLCanvasElement>()
const hourFormat = new Intl.DateTimeFormat('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const dayFormat = new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric' })
const series = ['succeeded', 'failed'] as const

function drawTrend() {
  const canvas = chart.value
  const rows = props.overview.timeline
  if (!canvas || !rows.length) return
  const width = canvas.clientWidth
  const height = canvas.clientHeight
  if (!width || !height) return

  const context = canvas.getContext('2d')
  if (!context) return
  const scale = window.devicePixelRatio || 1
  canvas.width = Math.round(width * scale)
  canvas.height = Math.round(height * scale)
  context.scale(scale, scale)
  context.font = '11px system-ui'

  const theme = getComputedStyle(canvas)
  const max = Math.max(1, ...rows.map(row => Math.max(row.succeeded, row.failed)))
  const step = Math.max(1, Math.ceil(max / 4))
  const values = rows.map(row => Date.parse(row.started_at))
  const first = values[0]!
  const span = values.at(-1)! - first
  const format = span > 3 * 86_400_000 ? dayFormat : hourFormat
  const left = Math.ceil(context.measureText(String(step * 4)).width) + 15
  const right = width - 10
  const top = 10
  const bottom = height - 27
  const x = (time: number) => span ? left + (right - left) * (time - first) / span : (left + right) / 2
  const y = (value: number) => bottom - value / (step * 4) * (bottom - top)
  context.strokeStyle = theme.getPropertyValue('--border')
  context.fillStyle = theme.getPropertyValue('--muted')
  context.textAlign = 'right'

  for (let index = 0; index <= 4; index++) {
    const value = index * step
    const ordinate = y(value)
    context.beginPath()
    context.moveTo(left, ordinate)
    context.lineTo(right, ordinate)
    context.stroke()
    context.fillText(String(value), left - 6, ordinate + 3)
  }
  const labels = Math.min(values.length, Math.max(2, Math.floor(width / 100)))
  for (let index = 0; index < labels; index++) {
    const position = labels === 1 ? 0 : Math.round(index * (values.length - 1) / (labels - 1))
    const time = values[position]!
    context.textAlign = labels === 1 ? 'center' : index === 0 ? 'left' : index === labels - 1 ? 'right' : 'center'
    context.fillText(format.format(time), x(time), height - 5)
  }
  for (const key of series) {
    const color = theme.getPropertyValue(colors[key])
    context.strokeStyle = color
    context.fillStyle = color
    context.lineWidth = 2
    context.lineJoin = 'round'
    context.beginPath()
    rows.forEach((row, index) => {
      const point = x(values[index]!)
      if (index === 0) context.moveTo(point, y(row[key]))
      else context.lineTo(point, y(row[key]))
    })
    context.stroke()
    if (rows.length === 1) {
      context.beginPath()
      context.arc(x(first), y(rows[0]![key]), 3, 0, Math.PI * 2)
      context.fill()
    }
  }
}

watchEffect(drawTrend, { flush: 'post' })
watch(chart, (canvas, _old, onCleanup) => {
  if (!canvas) return
  const resize = new ResizeObserver(drawTrend)
  const theme = new MutationObserver(drawTrend)
  resize.observe(canvas)
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  onCleanup(() => { resize.disconnect(); theme.disconnect() })
})
</script>

<template>
  <div class="overview-dashboard" aria-label="图表仪表盘" role="region">
    <section class="admin-panel trend-panel">
      <h2>调用趋势</h2>
      <template v-if="overview.timeline.length">
        <div class="chart-legend">
          <span v-for="key in series" :key="key"><i :style="{ background: 'var(' + colors[key] + ')' }" aria-hidden="true"></i>{{ invocationStatuses[key] }}</span>
        </div>
        <canvas ref="chart" aria-hidden="true" />
      </template>
      <p v-else class="admin-feedback">所选时段暂无趋势数据。</p>
    </section>
    <section class="admin-panel status-panel">
      <h2>调用状态</h2>
      <div class="status-chart">
        <div class="status-ring" :style="{ background: ring }" aria-hidden="true">
          <div><strong>{{ overview.total }}</strong><span>总调用</span></div>
        </div>
        <ul class="chart-status-list">
          <li v-for="{ status, color, label } in statuses" :key="status">
            <RouterLink :to="{ name: 'admin-invocations', query: { ...filters, status } }">
              <span><i :style="{ background: color }" aria-hidden="true"></i>{{ label }}</span><strong>{{ overview[status] }}</strong>
            </RouterLink>
          </li>
        </ul>
      </div>
    </section>
    <section class="admin-panel gauge-panel">
      <h2>成功率仪表</h2>
      <div class="gauge">
        <div class="gauge-scale" :style="{ '--fraction': (overview.success_rate ?? 0) * .5 + 'turn' }" aria-hidden="true"></div>
        <strong>{{ successRate }}</strong>
      </div>
      <p class="gauge-caption">{{ overview.success_rate === null
        ? '暂无成功或失败的调用。'
        : overview.succeeded + ' 次成功 / ' + (overview.succeeded + overview.failed) + ' 次成功或失败' }}</p>
    </section>
    <section class="admin-panel error-panel">
      <h2>错误分布</h2>
      <ul v-if="overview.errors.length" class="chart-errors">
        <li v-for="item in overview.errors" :key="item.error_code">
          <RouterLink :to="{ name: 'admin-invocations', query: { ...filters, error_code: item.error_code } }">
            <span>{{ item.error_code }}</span>
            <span class="error-track" aria-hidden="true"><i :style="{ width: item.count / largestError * 100 + '%' }"></i></span>
            <strong>{{ item.count }}</strong>
          </RouterLink>
        </li>
      </ul>
      <p v-else class="admin-feedback">所选时段暂无错误记录。</p>
    </section>
  </div>
</template>

<style scoped>
.overview-dashboard { display:grid; grid-template-columns:repeat(12, minmax(0,1fr)); gap:14px; }
.trend-panel { grid-column:span 7; }
.status-panel { grid-column:span 5; }
.gauge-panel { grid-column:span 4; }
.error-panel { grid-column:span 8; }
.overview-dashboard .admin-panel { margin:0; }
canvas { display:block; width:100%; height:206px; margin:8px 0 12px; }
.chart-legend { display:flex; flex-wrap:wrap; gap:12px; color:var(--muted); font-size:13px; }
.chart-legend i, .chart-status-list i { display:inline-block; width:9px; height:9px; margin-inline-end:8px; border-radius:100%; }
.status-chart { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-around; gap:16px; }
.status-ring { display:grid; place-items:center; width:clamp(112px, 11vw, 164px); aspect-ratio:1; padding:12px; border-radius:50%; }
.status-ring > div { display:grid; place-content:center; justify-items:center; width:100%; height:100%; background:var(--surface); border-radius:50%; }
.status-ring strong { font-size:clamp(17px, 2vw, 25px); }
.status-ring span { color:var(--muted); font-size:12px; }
.chart-status-list, .chart-errors { list-style:none; margin:0; padding:0; }
.chart-status-list { flex:1 1 135px; }
.chart-status-list a { display:flex; justify-content:space-between; gap:8px; padding:5px 0; color:var(--ink); }
.chart-errors a { display:grid; grid-template-columns:minmax(0,1fr) minmax(30px,.8fr) minmax(3ch,auto); align-items:center; gap:10px; padding:7px 0; color:var(--ink); overflow-wrap:anywhere; }
.chart-status-list a:hover, .chart-errors a:hover { color:var(--accent-ink); text-decoration:underline; }
.error-track { display:block; height:7px; overflow:hidden; background:var(--canvas); border-radius:99px; }
.error-track i { display:block; height:100%; background:var(--error); border-radius:99px; }
.gauge { position:relative; width:146px; margin:15px auto 6px; text-align:center; }
.gauge-scale { position:relative; width:100%; aspect-ratio:2; border-radius:99px 99px 0 0; overflow:hidden; }
.gauge-scale::before, .gauge-scale::after { content:''; position:absolute; inset:0 0 auto; aspect-ratio:1; border-radius:50%; }
.gauge-scale::before { background:conic-gradient(from 270deg, var(--success) 0turn var(--fraction), var(--border) var(--fraction) .5turn, transparent .5turn); }
.gauge-scale::after { inset:10px 10px auto; background:var(--surface); }
.gauge strong { position:absolute; bottom:2px; left:0; right:0; font-size:23px; }
.gauge-caption { margin:0; text-align:center; color:var(--muted); font-size:13px; }
@media (max-width:850px) {
  .overview-dashboard { grid-template-columns:minmax(0,1fr); }
  .overview-dashboard > section { grid-column:auto; }
}
</style>
