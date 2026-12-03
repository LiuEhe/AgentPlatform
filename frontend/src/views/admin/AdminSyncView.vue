<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { createSyncBatch, getSyncSource, listSyncBatches } from '../../api/admin'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import { hasPermission } from '../../features/admin/permissions'
import { syncStatuses, type SyncSource } from '../../features/admin/types'
import { useAdminPage } from '../../features/admin/useAdminPage'
import { formatAdminTime, useAdminTask } from '../../features/admin/useAdminTask'
import { useAuth } from '../../features/auth/useAuth'

const router = useRouter()
const auth = useAuth()
const canManage = computed(() => hasPermission(auth.permissions.value, 'sync.manage'))
const source = ref<SyncSource>()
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
  <section>
    <div class="admin-heading">
      <div><h1>用户同步</h1><p>读取企业目录，预览账号差异后再确认应用。</p></div>
      <button v-if="canManage" class="button button-primary" type="button" :disabled="!source?.configured || mutation.busy.value" @click="create">生成预览</button>
    </div>
    <div class="admin-panel">
      <h2>目录来源</h2>
      <p v-if="source?.configured">{{ source.source_key }} · 已接入</p>
      <p v-else-if="source">待接入。接入企业人员目录后即可生成同步预览。</p>
      <AdminFeedback :busy="sourceTask.busy.value" :error="sourceTask.error.value" @retry="loadSource" />
      <AdminFeedback :busy="mutation.busy.value" :error="mutation.error.value" busy-text="正在读取目录并生成预览…" @retry="create" />
    </div>
    <div class="admin-panel">
      <h2>同步批次</h2>
      <ul class="admin-records">
        <li v-for="batch in items" :key="batch.batch_id" class="admin-record">
          <div class="admin-record-main">
            <RouterLink :to="{ name: 'admin-sync-batch', params: { id: batch.batch_id } }">{{ formatAdminTime(batch.created_at) }} · {{ batch.source_key }}</RouterLink>
            <p class="admin-record-note">{{ batch.batch_id }}<template v-if="batch.error_code"> · {{ batch.error_code }}</template></p>
          </div>
          <span class="admin-badge">{{ syncStatuses[batch.status] }}</span>
        </li>
      </ul>
      <AdminFeedback :busy="busy" :error="error" :empty="!items.length ? '暂无同步批次。' : ''"
        :more="Boolean(cursor)" @retry="retry" @more="load(true)" />
    </div>
  </section>
</template>
