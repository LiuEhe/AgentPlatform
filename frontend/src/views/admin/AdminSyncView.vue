<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { createSyncBatch, getSyncSource, listSyncBatches } from '../../api/admin'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import { hasPermission } from '../../features/admin/permissions'
import { syncActions, syncStatuses, type SyncAction, type SyncSource } from '../../features/admin/types'
import { useAdminPage } from '../../features/admin/useAdminPage'
import { formatAdminTime, useAdminTask } from '../../features/admin/useAdminTask'
import { useAuth } from '../../features/auth/useAuth'

const router = useRouter()
const auth = useAuth()
const canManage = computed(() => hasPermission(auth.permissions.value, 'sync.manage'))
const source = ref<SyncSource>()
const actions = Object.entries(syncActions) as [SyncAction, string][]
const sourceTask = useAdminTask()
const mutation = useAdminTask()
const { items, cursor, busy, error, load, retry } = useAdminPage((_, next, signal) => listSyncBatches(next, signal))
function loadSource() { void sourceTask.run(getSyncSource, value => { source.value = value }) }
function create() {
  if (!source.value?.configured || !canManage.value) return
  void mutation.run(createSyncBatch, batch => { void router.push({ name: 'admin-sync-batch', params: { id: batch.batch_id } }) })
}
onMounted(loadSource)
</script>

<template>
  <section class="admin-page-stack">
    <div class="admin-heading">
      <div><h1>目录同步</h1><p>读取企业目录，预览账号差异后再确认应用。</p></div>
    </div>
    <div class="admin-panel">
      <div class="admin-section-bar"><h2>目录来源</h2><span v-if="source" class="admin-badge" :data-tone="source.configured ? 'success' : undefined">{{ source.configured ? '已接入' : '待接入' }}</span></div>
      <code v-if="source?.configured" class="admin-mono">{{ source.source_key }}</code>
      <p v-else-if="source" class="admin-record-note">接入企业人员目录后即可生成同步预览。</p>
      <AdminFeedback :busy="sourceTask.busy.value" :error="sourceTask.error.value" @retry="loadSource" />
      <AdminFeedback :busy="mutation.busy.value" :error="mutation.error.value" busy-text="正在读取目录并生成预览…" @retry="create" />
      <div v-if="canManage" class="admin-actions admin-filter-actions">
        <button class="button button-primary" type="button" :disabled="!source?.configured || mutation.busy.value" @click="create">生成预览</button>
      </div>
    </div>
    <div class="admin-panel">
      <h2 id="sync-batches">同步批次</h2>
      <div v-if="items.length" class="admin-data-wrap" role="region" aria-labelledby="sync-batches" tabindex="0">
        <table class="admin-data" aria-labelledby="sync-batches">
          <thead><tr><th scope="col">批次 / 来源</th><th scope="col">生成时间</th><th scope="col">状态</th><th scope="col">差异</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="batch in items" :key="batch.batch_id">
            <th scope="row">{{ batch.source_key }}<code class="admin-metadata">{{ batch.batch_id }}</code></th>
            <td><time :datetime="batch.created_at">{{ formatAdminTime(batch.created_at) }}</time></td>
            <td><span class="admin-badge" :data-tone="batch.status === 'applied' ? 'success' : batch.status === 'failed' ? 'danger' : 'running'">{{ syncStatuses[batch.status] }}</span></td>
            <td><code v-if="batch.error_code">{{ batch.error_code }}</code>
              <ul v-else class="admin-tag-list"><li v-for="[action, label] in actions" :key="action" class="admin-badge">{{ label }} {{ batch.counts[action] }}</li></ul>
            </td>
            <td><RouterLink class="admin-inline-link" :to="{ name: 'admin-sync-batch', params: { id: batch.batch_id } }">查看批次</RouterLink></td>
          </tr></tbody>
        </table>
      </div>
      <AdminFeedback :busy="busy" :error="error" :empty="!items.length ? '暂无同步批次。' : ''"
        :more="Boolean(cursor)" @retry="retry" @more="load(true)" />
    </div>
  </section>
</template>
