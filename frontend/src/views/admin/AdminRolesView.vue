<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { createRole, listRoles, updateRole } from '../../api/admin'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import AdminFeedback from '../../features/admin/AdminFeedback.vue'
import { adminSections, hasPermission, permissionLabels, type AdminPermission } from '../../features/admin/permissions'
import type { AdminRole } from '../../features/admin/types'
import { useAdminTask } from '../../features/admin/useAdminTask'

const roles = ref<AdminRole[]>([])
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
const visible = computed(() => adminSections.filter(item => hasPermission(selected.value, item.permission)))
function load() { void run(listRoles, value => { roles.value = value.items }) }
function edit(role: AdminRole | null) {
  chosen.value = role
  name.value = role?.name || ''
  selected.value = [...role?.permissions || []]
  fieldError.value = ''
  message.value = ''
  editing.value = true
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
  void mutation.run(signal => role ? updateRole(role.role_id, input, signal) : createRole(input, signal), () => {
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
    <div class="admin-panel">
      <ul class="admin-records">
        <li v-for="role in roles" :key="role.role_id" class="admin-record">
          <div class="admin-record-main"><strong>{{ role.name }}</strong> <span v-if="role.protected" class="admin-badge">预设</span>
            <p class="admin-record-note">{{ role.permissions.map(permission => permissionLabels[permission as AdminPermission] || permission).join('、') || '暂无权限' }}</p>
          </div>
          <button v-if="!role.protected" class="button" type="button" @click="edit(role)">编辑</button>
        </li>
      </ul>
      <AdminFeedback :busy="busy" :error="error" :empty="!roles.length ? '暂无角色。' : ''" @retry="load" />
    </div>
    <form v-if="editing" class="admin-panel" novalidate @submit.prevent="requestSave">
      <h2>{{ chosen ? '编辑角色' : '创建角色' }}</h2>
      <label class="admin-field">角色名称
        <input ref="nameInput" v-model="name" class="admin-control" maxlength="80" :aria-invalid="Boolean(fieldError)" aria-describedby="role-name-error" />
      </label>
      <p v-if="fieldError" id="role-name-error" class="admin-feedback admin-feedback-error" role="alert">{{ fieldError }}</p>
      <fieldset v-for="group in groups" :key="group.label" class="admin-checks">
        <legend>{{ group.label }}</legend>
        <label v-for="permission in group.permissions" :key="permission"><input v-model="selected" type="checkbox" :value="permission" />{{ permissionLabels[permission] }}</label>
      </fieldset>
      <p class="admin-record-note">可见菜单：{{ visible.map(item => item.label).join('、') || '无' }}</p>
      <div class="admin-actions">
        <button class="button button-primary" type="submit">保存角色</button>
        <button class="button" type="button" @click="editing = false">取消</button>
      </div>
    </form>
    <ConfirmDialog :open="confirm" title="保存角色权限？" :subject="name" subject-label="角色"
      confirm-label="保存" :busy="mutation.busy.value" @update:open="confirm = $event" @confirm="save">
      <p>保存后，已分配该角色的用户按新权限访问后台。</p>
      <p v-if="mutation.error.value" class="admin-feedback admin-feedback-error" role="alert">{{ mutation.error.value }}</p>
    </ConfirmDialog>
  </section>
</template>
