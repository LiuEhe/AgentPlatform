<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { createRole, listRoles, updateRole } from '../api'
import ConfirmDialog from '../../shared/components/ConfirmDialog.vue'
import AppCheckbox from '../../shared/components/AppCheckbox.vue'
import AdminFeedback from '../features/AdminFeedback.vue'
import { adminSections, hasPermission, permissionLabels, type AdminPermission } from '../features/permissions'
import type { AdminRole } from '../features/types'
import { useAdminTask } from '../features/useAdminTask'

const roles = ref<AdminRole[]>([])
const selectedRoleId = ref('')
const chosen = ref<AdminRole | null>(null)
const editing = ref(false)
const name = ref('')
const selected = ref<string[]>([])
const nameInput = ref<HTMLInputElement>()
const fieldError = ref('')
const message = ref('')
const confirm = ref(false)
const { busy, error, run } = useAdminTask()
const mutation = useAdminTask()
const groups: { label: string; permissions: AdminPermission[] }[] = [
  { label: '智能体运营', permissions: ['monitoring.read', 'agents.read', 'agents.manage'] },
  { label: '账号与同步', permissions: ['users.read', 'users.manage', 'sync.read', 'sync.manage'] },
  { label: '审计', permissions: ['audit.read'] },
]
const currentRole = computed(() => roles.value.find(role => role.role_id === selectedRoleId.value) ?? roles.value[0])
const visible = computed(() => {
  const permissions = editing.value ? selected.value : currentRole.value?.permissions ?? []
  return adminSections.filter(item => hasPermission(permissions, item.permission))
})
const readOnlyGroups = computed(() => [
  ...groups.map(group => ({ ...group, permissions: group.permissions.filter(key => currentRole.value?.permissions.includes(key)) })),
  { label: '角色管理', permissions: currentRole.value?.permissions.includes('roles.manage') ? ['roles.manage' as const] : [] },
].filter(group => group.permissions.length))
function load() { void run(listRoles, value => { roles.value = value.items }) }
function selectRole(role: AdminRole) {
  selectedRoleId.value = role.role_id
  editing.value = false
}
async function edit(role: AdminRole | null) {
  chosen.value = role
  name.value = role?.name || ''
  selected.value = [...role?.permissions || []]
  fieldError.value = ''
  message.value = ''
  editing.value = true
  await nextTick()
  nameInput.value?.focus()
}
function requestSave() {
  if (!name.value.trim()) {
    fieldError.value = '请输入角色名称。'
    nameInput.value?.focus()
    return
  }
  fieldError.value = ''
  confirm.value = true
}
function save() {
  const role = chosen.value
  const input = { name: name.value.trim(), permissions: [...selected.value] }
  void mutation.run(signal => role ? updateRole(role.role_id, input, signal) : createRole(input, signal), value => {
    roles.value = [...roles.value.filter(item => item.role_id !== value.role_id), value]
    selectedRoleId.value = value.role_id
    confirm.value = false
    editing.value = false
    message.value = '角色已保存，授权对相关账号的下一次请求生效。'
    load()
  })
}
onMounted(load)
</script>

<template>
  <section>
    <div class="admin-heading"><div><h1>角色与权限</h1><p>为用户分配角色，按固定权限点控制后台功能。</p></div><button class="button button-primary" type="button" @click="edit(null)">创建角色</button></div>
    <p v-if="message" class="admin-feedback" role="status">{{ message }}</p>
    <div class="roles-layout">
    <section class="admin-panel" aria-labelledby="role-list-title">
      <h2 id="role-list-title">角色列表</h2>
      <ul class="role-list">
        <li v-for="role in roles" :key="role.role_id">
          <button type="button" class="role-select" :aria-pressed="role.role_id === currentRole?.role_id"
            :disabled="mutation.busy.value" @click="selectRole(role)">
            <span>{{ role.name }}<small class="admin-metadata">{{ role.permissions.length }} 项权限</small></span>
            <span class="admin-badge">{{ role.protected ? '预设' : '自定义' }}</span>
          </button>
        </li>
      </ul>
      <AdminFeedback :busy="busy" :error="error" :empty="!roles.length ? '暂无角色。' : ''" @retry="load" />
    </section>
    <form v-if="editing" class="admin-panel" novalidate @submit.prevent="requestSave">
      <h2>{{ chosen ? '编辑角色' : '创建角色' }}</h2>
      <label class="admin-field">角色名称
        <input ref="nameInput" v-model="name" class="admin-control" maxlength="80" :aria-invalid="Boolean(fieldError)" aria-describedby="role-name-error" />
      </label>
      <p v-if="fieldError" id="role-name-error" class="admin-feedback admin-feedback-error" role="alert">{{ fieldError }}</p>
      <div class="role-permissions">
        <fieldset v-for="group in groups" :key="group.label" class="admin-checks">
          <legend>{{ group.label }}</legend>
          <AppCheckbox v-for="permission in group.permissions" :key="permission" v-model="selected" :value="permission">{{ permissionLabels[permission] }}</AppCheckbox>
        </fieldset>
      </div>
      <div class="role-menus" aria-live="polite"><h3>菜单预览</h3>
        <ul v-if="visible.length" class="admin-tag-list"><li v-for="item in visible" :key="item.name" class="admin-badge" data-tone="running">{{ item.label }}</li></ul>
        <p v-else class="admin-record-note">暂无可见后台菜单。</p>
      </div>
      <div class="admin-actions admin-filter-actions">
        <button class="button button-primary" type="submit">保存角色</button>
        <button class="button" type="button" @click="editing = false">取消</button>
      </div>
    </form>
    <section v-else-if="currentRole" class="admin-panel">
      <div class="admin-section-bar"><div><h2>{{ currentRole.name }}</h2><p v-if="currentRole.protected" class="admin-record-note">预设角色 · 只读</p></div>
        <button v-if="!currentRole.protected" type="button" class="button" @click="edit(currentRole)">编辑权限</button>
      </div>
      <div v-if="readOnlyGroups.length" class="role-permissions">
        <section v-for="group in readOnlyGroups" :key="group.label"><h3>{{ group.label }}</h3>
          <ul class="admin-text-list"><li v-for="key in group.permissions" :key="key">{{ permissionLabels[key] }}</li></ul>
        </section>
      </div>
      <p v-else class="admin-record-note">此角色暂无权限。</p>
      <div class="role-menus"><h3>菜单预览</h3>
        <ul v-if="visible.length" class="admin-tag-list"><li v-for="item in visible" :key="item.name" class="admin-badge" data-tone="running">{{ item.label }}</li></ul>
        <p v-else class="admin-record-note">暂无可见后台菜单。</p>
      </div>
    </section>
    </div>
    <ConfirmDialog :open="confirm" title="保存角色权限？" :subject="name" subject-label="角色"
      confirm-label="保存" :busy="mutation.busy.value" @update:open="confirm = $event" @confirm="save">
      <p>保存后，已分配该角色的用户按新权限访问后台。</p>
      <p v-if="mutation.error.value" class="admin-feedback admin-feedback-error" role="alert">{{ mutation.error.value }}</p>
    </ConfirmDialog>
  </section>
</template>

<style scoped>
.roles-layout { display:grid; grid-template-columns:minmax(200px, .7fr) minmax(0, 2fr); gap:16px; align-items:start; }
.roles-layout > .admin-panel { margin:0; }
.role-list { display:grid; gap:6px; list-style:none; margin:0; padding:0; }
.role-select { display:flex; align-items:center; justify-content:space-between; gap:8px; width:100%; padding:10px; border:1px solid var(--border); border-radius:8px; text-align:start; overflow-wrap:anywhere; }
.role-select[aria-pressed='true'] { border-color:var(--accent); background:var(--accent-soft); color:var(--accent-ink); }
.role-permissions { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,155px),1fr)); gap:12px; margin-top:14px; }
.role-permissions > * { min-width:0; margin:0; padding:10px; border:1px solid var(--border); border-radius:8px; }
.role-menus { margin-top:16px; padding-top:12px; border-top:1px solid var(--border); }
.role-menus h3, .role-permissions h3 { margin:0 0 8px; font-size:15px; }
@media (max-width:920px) { .roles-layout { grid-template-columns:minmax(0,1fr); } }
</style>
