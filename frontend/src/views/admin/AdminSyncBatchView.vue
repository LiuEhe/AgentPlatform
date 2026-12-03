<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { applySyncBatch, getSyncBatch, listSyncItems } from '../../api/admin'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import AdminChoice from '../../features/admin/AdminChoice.vue'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import { hasPermission } from '../../features/admin/permissions'
import { syncActions, syncStatuses, type SyncAction, type SyncBatch } from '../../features/admin/types'
import { useAdminPage } from '../../features/admin/useAdminPage'
import { formatAdminTime, useAdminTask } from '../../features/admin/useAdminTask'
import { useAuth } from '../../features/auth/useAuth'

const route = useRoute()
const id = String(route.params.id)
const auth = useAuth()
const batch = ref<SyncBatch>()
const meta = useAdminTask()
const mutation = useAdminTask()
const { items, cursor, busy, error, load, retry } = useAdminPage((_, next, signal) => listSyncItems(id, next, signal))
const canConfirm = computed(() => batch.value?.status === 'preview' && hasPermission(auth.permissions.value, 'sync.manage'))
const canAudit = computed(() => hasPermission(auth.permissions.value, 'audit.read'))
const selectedAction = ref('')
const disable = ref<string[]>([])
const binding = ref<Record<string, string>>({})
const bindings = computed(() => Object.entries(binding.value).filter(([, user]) => user).map(([item_id, user_id]) => ({ item_id, user_id })))
const confirm = ref(false)
const actions = Object.entries(syncActions) as [SyncAction, string][]
const visible = computed(() => items.value.filter(item => !selectedAction.value || item.action === selectedAction.value))
const options = [{ value: '', label: '全部' }, ...actions.map(([value, label]) => ({ value, label }))]
function loadMeta() {
  void meta.run(signal => getSyncBatch(id, signal), value => { batch.value = value })
}
function apply() {
  if (!canConfirm.value) return
  void mutation.run(signal => applySyncBatch(id, {
    confirmed_disable_item_ids: [...disable.value], bindings: bindings.value,
  }, signal), value => {
    batch.value = value
    confirm.value = false
    void load()
  })
}
onMounted(loadMeta)
</script>

<template>
  <section>
    <RouterLink class="admin-back" :to="{ name: 'admin-sync' }">返回同步批次</RouterLink>
    <div class="admin-heading">
      <div><h1>同步批次</h1><p v-if="batch">{{ batch.source_key }} · {{ formatAdminTime(batch.created_at) }} · {{ syncStatuses[batch.status] }}</p></div>
      <button v-if="canConfirm" type="button" class="button button-primary" @click="confirm = true">应用已确认变更</button>
    </div>
    <AdminFeedback :busy="meta.busy.value" :error="meta.error.value" @retry="loadMeta" />
    <template v-if="batch">
      <p v-if="batch.status === 'failed'" class="admin-feedback admin-feedback-error" role="alert">本批次无法应用（{{ batch.error_code }}）。请返回同步页面重新生成。</p>
      <div v-if="batch.status === 'applied'" class="admin-actions">
        <p class="admin-feedback" role="status">已于 {{ formatAdminTime(batch.applied_at) }} 应用。</p>
        <RouterLink v-if="canAudit" :to="{ name: 'admin-audit', query: { target_type: 'sync_batch', target_id: id } }">查看审计</RouterLink>
      </div>
      <div class="admin-metrics"><div v-for="[action, label] in actions" :key="action" class="admin-metric"><span>{{ label }}</span><strong>{{ batch.counts[action] }}</strong></div></div>
      <div class="admin-panel">
        <div class="admin-toolbar"><AdminChoice v-model="selectedAction" label="差异类型" :options="options" /></div>
        <ul class="admin-records">
          <li v-for="item in visible" :key="item.item_id" class="admin-record">
            <div class="admin-record-main">
              <strong>{{ item.display_name || item.external_id }}</strong> <span class="admin-badge">{{ syncActions[item.action] }}</span>
              <p class="admin-record-note">{{ item.username || '无平台账号' }}<template v-if="item.email"> · {{ item.email }}</template></p>
            </div>
            <template v-if="canConfirm">
              <label v-if="item.action === 'disable'" class="admin-checkbox"><input v-model="disable" :value="item.item_id" type="checkbox" />确认停用并撤销登录</label>
              <AdminChoice v-else-if="item.action === 'conflict' && item.candidates.length" :model-value="binding[item.item_id] || ''" label="绑定现有账号"
                :options="[{ value: '', label: '跳过' }, ...item.candidates.map(candidate => ({value: candidate.user_id, label: candidate.display_name + ' · ' + candidate.username}))]"
                @update:model-value="binding[item.item_id] = $event" />
              <p v-else-if="item.action === 'conflict' || item.action === 'missing'" class="admin-record-note">只记录差异</p>
            </template>
            <span v-else-if="batch.status === 'applied'" class="admin-badge">{{ item.applied ? '已应用' : '未应用' }}</span>
          </li>
        </ul>
        <AdminFeedback :busy="busy" :error="error" :empty="!visible.length ? '当前页没有符合条件的差异。' : ''" :more="Boolean(cursor)" @retry="retry" @more="load(true)" />
      </div>
      <ConfirmDialog :open="confirm" title="应用同步批次？" confirm-label="应用" :busy="mutation.busy.value"
        :variant="disable.length ? 'danger' : 'default'" @update:open="confirm = $event" @confirm="apply">
        <p>新增 {{ batch.counts.create }}，更新 {{ batch.counts.update }}，绑定 {{ bindings.length }}，停用并撤销登录 {{ disable.length }}。</p>
        <p v-if="mutation.error.value" class="admin-feedback admin-feedback-error" role="alert">{{ mutation.error.value }}</p>
      </ConfirmDialog>
    </template>
  </section>
</template>
