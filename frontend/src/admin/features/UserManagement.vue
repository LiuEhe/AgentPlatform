<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { LockKeyhole, X } from '@lucide/vue'
import { createUser, getUserAvatar, getUserProfile, listRoles, listUsers, resetUserPassword, setUserRoles, setUserStatus } from '../api'
import { useAuth } from '../../shared/identity/useAuth'
import type { AuthTicket } from '../../shared/identity/types'
import UserAvatar from '../../shared/identity/UserAvatar.vue'
import ConfirmDialog from '../../shared/components/ConfirmDialog.vue'
import AppCheckbox from '../../shared/components/AppCheckbox.vue'
import AdminChoice from './AdminChoice.vue'
import { hasPermission } from './permissions'
import type { AdminRole, AdminUser, AdminUserProfile } from './types'
import { useAdminTask } from './useAdminTask'

const auth = useAuth(), users = ref<AdminUser[]>([]), cursor = ref<string | null>(null)
const busy = ref(false), error = ref(''), message = ref(''), dialog = ref<HTMLDialogElement>()
const target = ref<AdminUser | null>(null), username = ref(''), name = ref(''), password = ref('')
const statusTarget = ref<{ user: AdminUser; ticket: AuthTicket } | null>(null)
const roleTarget = ref<AdminUser | null>(null)
const roles = ref<AdminRole[]>([])
const assigned = ref<string[]>([])
const roleTask = useAdminTask()
const roleWrite = useAdminTask()
const filters = ref({ query: '', status: '', source_key: '' })
const fieldError = ref('')
const form = ref<HTMLFormElement>()
let activeFilters: Record<string, string> = {}
const canManage = computed(() => hasPermission(auth.permissions.value, 'users.manage'))
const canAssign = computed(() => hasPermission(auth.permissions.value, 'roles.manage'))
const statuses = [{ value: '', label: '全部' }, { value: 'active', label: '已启用' }, { value: 'disabled', label: '已停用' }]
const userRoles = (user: AdminUser | AdminUserProfile) => user.role_ids.map(id => roles.value.find(role => role.role_id === id)?.name || id).join('、') || '普通用户'
function canChange(user: AdminUser) { return canManage.value && user.username !== 'admin' && (!user.role_ids.length || canAssign.value) }
watch(auth.epoch, () => { statusTarget.value = null; roleTarget.value = null })
let alive = true
const detailDialog = ref<HTMLDialogElement>(), detailProfile = ref<AdminUserProfile | null>(null)
const loadDetailAvatar = computed(() => {
  const userId = detailProfile.value?.user_id
  return (signal: AbortSignal) => {
    if (!userId) throw new DOMException('用户资料已关闭', 'AbortError')
    return getUserAvatar(userId, signal)
  }
})
const detailBusy = ref(false), detailError = ref('')
let detailSequence = 0, detailController: AbortController | undefined
const genderNames = { male: '男', female: '女', other: '其他', undisclosed: '不愿透露' }
function closeDetails() {
  detailSequence++; detailController?.abort(); detailProfile.value = null
  detailDialog.value?.close()
}
onBeforeUnmount(closeDetails)
async function viewProfile(user: AdminUser) {
  const ticket = auth.captureAdmin(); if (!ticket) return
  const sequence = ++detailSequence
  detailController?.abort(); detailController = new AbortController()
  detailProfile.value = null; detailBusy.value = true; detailError.value = ''
  if (!detailDialog.value?.open) detailDialog.value?.showModal()
  try {
    const profile = await getUserProfile(user.user_id, detailController.signal)
    if (alive && sequence === detailSequence && auth.isCurrent(ticket)) detailProfile.value = profile
  } catch (reason) {
    if (alive && sequence === detailSequence && auth.isCurrent(ticket)) detailError.value = reason instanceof Error ? reason.message : '读取资料失败，请关闭后重试。'
  } finally { if (alive && sequence === detailSequence && auth.isCurrent(ticket)) detailBusy.value = false }
}
onBeforeUnmount(() => { alive = false; password.value = ''; dialog.value?.close() })
async function load(more = false) {
  const ticket = auth.captureAdmin(); if (!ticket || busy.value) return
  busy.value = true; error.value = ''
  try {
    const page = await listUsers(activeFilters, more ? cursor.value ?? undefined : undefined)
    if (alive && auth.isCurrent(ticket)) { users.value = more ? [...users.value, ...page.items] : page.items; cursor.value = page.next_cursor }
  } catch (reason) { if (alive && auth.isCurrent(ticket)) error.value = reason instanceof Error ? reason.message : '读取失败。' }
  finally { if (alive && auth.isCurrent(ticket)) busy.value = false }
}
onMounted(() => { void load(); void roleTask.run(listRoles, value => { roles.value = value.items }) })
function filter() {
  activeFilters = { ...filters.value }
  void load()
}
function resetFilters() {
  filters.value = { query: '', status: '', source_key: '' }
  filter()
}
function open(user: AdminUser | null) {
  if (!canManage.value || (user && !canChange(user))) return
  target.value = user; username.value = ''; name.value = ''; password.value = ''; error.value = ''; message.value = ''
  fieldError.value = ''
  dialog.value?.showModal()
}
async function save() {
  const ticket = auth.captureAdmin(); if (!ticket || busy.value || !canManage.value) return
  fieldError.value = ''
  let invalid = ''
  if (!target.value && !/^[a-z][a-z0-9_]{2,31}$/i.test(username.value.trim())) {
    invalid = 'username'; fieldError.value = '用户名须以字母开头，长度为 3–32 位，只能包含字母、数字和下划线。'
  } else if (!target.value && !name.value.trim()) {
    invalid = 'display_name'; fieldError.value = '请输入显示名称。'
  } else if ([...password.value].length < 6 || [...password.value].length > 20) {
    invalid = 'password'; fieldError.value = '临时密码须为 6–20 个字符。'
  }
  if (invalid) {
    form.value?.querySelector<HTMLInputElement>(`[name="${invalid}"]`)?.focus()
    return
  }
  busy.value = true; error.value = ''
  try {
    if (target.value) await resetUserPassword(target.value.user_id, password.value)
    else await createUser({ username: username.value, display_name: name.value, temporary_password: password.value })
    if (alive && auth.isCurrent(ticket)) { dialog.value?.close(); message.value = target.value ? '密码已重置，该用户需重新登录并修改临时密码。' : '普通用户已创建，首次登录需修改临时密码。' }
  } catch (reason) { if (alive && auth.isCurrent(ticket)) error.value = reason instanceof Error ? reason.message : '保存失败。' }
  finally { if (alive && auth.isCurrent(ticket)) busy.value = false }
  if (alive && auth.isCurrent(ticket) && !dialog.value?.open) await load()
}
function toggle(user: AdminUser) {
  const ticket = auth.captureAdmin(); if (!ticket || busy.value || !canChange(user)) return
  statusTarget.value = { user: { ...user }, ticket }
}
async function confirmStatus() {
  const pending = statusTarget.value
  statusTarget.value = null
  if (!pending || !auth.isCurrent(pending.ticket) || !canChange(pending.user) || busy.value) return
  const { user, ticket } = pending
  busy.value = true; error.value = ''
  try { await setUserStatus(user.user_id, user.status === 'active' ? 'disabled' : 'active') }
  catch (reason) { if (alive && auth.isCurrent(ticket)) error.value = reason instanceof Error ? reason.message : '操作失败。' }
  finally { if (alive && auth.isCurrent(ticket)) busy.value = false }
  if (alive && auth.isCurrent(ticket)) await load()
}
function openRoles(user: AdminUser) {
  if (!canAssign.value || user.username === 'admin' || roleTask.busy.value || roleTask.error.value) return
  roleTarget.value = user
  assigned.value = [...user.role_ids]
}
function saveRoles() {
  const user = roleTarget.value
  if (!user || !canAssign.value) return
  void roleWrite.run(signal => setUserRoles(user.user_id, assigned.value, signal), () => {
    roleTarget.value = null
    message.value = '角色分配已保存。'
    void load()
  })
}
</script>
<template>
  <div class="auth-management">
    <div class="auth-management-heading"><div><h1>用户管理</h1><p class="muted">查看账号资料与来源，管理账号状态和后台角色。</p></div><button v-if="canManage" class="button button-primary" :disabled="busy" @click="open(null)">创建用户</button></div>
    <form class="admin-panel" novalidate @submit.prevent="filter">
      <h2>筛选条件</h2>
      <div class="admin-filter-grid">
      <label class="admin-field">用户名或显示名称<input v-model="filters.query" class="admin-control" maxlength="128" /></label>
      <AdminChoice v-model="filters.status" label="账号状态" :options="statuses" />
      <label class="admin-field">来源标识<input v-model="filters.source_key" class="admin-control" maxlength="64" placeholder="local 或目录来源标识" /></label>
      </div>
      <div class="admin-actions admin-filter-actions">
        <button type="submit" class="button button-primary" :disabled="busy">应用筛选</button>
        <button type="button" class="button" :disabled="busy" @click="resetFilters">重置筛选</button>
      </div>
    </form>
    <p v-if="error && !dialog?.open" class="auth-error" role="alert">{{ error }} <button class="text-button" @click="load()">重试</button></p>
    <p v-if="message" class="auth-success" role="status">{{ message }}</p>
    <section class="admin-panel" aria-labelledby="admin-user-results">
    <div class="admin-section-bar"><h2 id="admin-user-results">账号列表</h2><span v-if="users.length" class="admin-record-note">已加载 {{ users.length }} 条</span></div>
    <div v-if="users.length" class="admin-data-wrap" role="region" aria-labelledby="admin-user-results" tabindex="0"><table class="admin-data" aria-labelledby="admin-user-results"><thead><tr><th scope="col">用户</th><th scope="col">来源</th><th scope="col">状态</th><th scope="col">角色</th><th scope="col">操作</th></tr></thead>
      <tbody><tr v-for="user in users" :key="user.user_id">
        <th scope="row">{{ user.display_name }}<span class="admin-metadata">{{ user.username }}</span></th>
        <td>{{ user.source_key || '本地' }}</td>
        <td><span class="admin-badge" :data-tone="user.status === 'active' ? 'success' : undefined">{{ user.status === 'active' ? '已启用' : '已停用' }}</span><small v-if="user.must_change_password" class="admin-metadata">需改密</small></td>
        <td>{{ userRoles(user) }}</td>
        <td><button class="text-button" :data-profile-user="user.user_id" @click="viewProfile(user)">查看资料</button>
          <span v-if="user.username === 'admin'" class="muted">内置管理员</span>
          <div v-else class="account-menu">
            <template v-if="canChange(user)"><button class="text-button" :disabled="busy" @click="toggle(user)">{{ user.status === 'active' ? '停用' : '启用' }}</button><button class="text-button" :disabled="busy" @click="open(user)">重置密码</button></template>
            <button v-if="canAssign" type="button" class="text-button" :disabled="roleTask.busy.value || Boolean(roleTask.error.value)" @click="openRoles(user)">分配角色</button>
          </div>
        </td>
      </tr></tbody>
    </table></div>
    <p v-if="busy" role="status">正在处理…</p><button v-if="cursor" class="button" :disabled="busy" @click="load(true)">加载更多</button>
    <p v-if="!busy && !error && !users.length" class="admin-feedback">没有符合条件的账号。</p>
    </section>
    <p v-if="roleTask.error.value" class="admin-feedback admin-feedback-error" role="alert">{{ roleTask.error.value }} <button class="button" type="button" @click="roleTask.run(listRoles, value => { roles = value.items })">重试读取角色</button></p>
    <ConfirmDialog id="user-status" :open="statusTarget !== null" :title="statusTarget?.user.status === 'active' ? '停用账号？' : '启用账号？'"
      :confirm-label="statusTarget?.user.status === 'active' ? '停用账号' : '启用账号'" :variant="statusTarget?.user.status === 'active' ? 'danger' : 'default'"
      :subject="statusTarget?.user.username" subject-label="用户名" :busy="busy" @update:open="open => { if (!open) statusTarget = null }" @confirm="confirmStatus">
      <p>{{ statusTarget?.user.status === 'active' ? '停用后，该账号的所有登录立即失效。历史内容将保留。' : '启用后，该账号可以重新登录。历史内容保持不变。' }}</p>
    </ConfirmDialog>
    <ConfirmDialog :open="Boolean(roleTarget)" title="分配后台角色" :subject="roleTarget?.username"
      subject-label="用户名" confirm-label="保存角色" :busy="roleWrite.busy.value"
      @update:open="open => { if (!open) roleTarget = null }" @confirm="saveRoles">
      <fieldset class="admin-checks"><legend>可分配角色</legend>
        <AppCheckbox v-for="role in roles" :key="role.role_id" v-model="assigned" :value="role.role_id">{{ role.name }}</AppCheckbox>
      </fieldset>
      <p v-if="roleWrite.error.value" class="auth-error" role="alert">{{ roleWrite.error.value }}</p>
    </ConfirmDialog>
    <dialog id="profile-dialog" ref="detailDialog" class="profile-detail-dialog" aria-labelledby="profile-dialog-title" @close="closeDetails">
      <div class="account-dialog-heading"><div><h2 id="profile-dialog-title">用户资料</h2><p>由用户本人维护</p></div><button type="button" class="icon-button" aria-label="关闭用户资料" @click="closeDetails"><X :size="20" /></button></div>
      <div class="profile-detail-body">
      <p v-if="detailBusy" role="status">正在读取资料…</p><p v-if="detailError" class="auth-error" role="alert">{{ detailError }}</p>
      <template v-if="detailProfile">
        <div class="profile-detail-person"><UserAvatar :has-avatar="detailProfile.has_avatar" :revision="detailProfile.updated_at" :alt="detailProfile.display_name" :load-avatar="loadDetailAvatar" :capture-ticket="auth.captureAdmin" /><div><strong>{{ detailProfile.display_name }}</strong><p>{{ detailProfile.username }}</p></div><span class="badge">{{ userRoles(detailProfile) }}</span></div>
        <dl class="profile-detail-fields"><div><dt>性别</dt><dd>{{ detailProfile.gender ? genderNames[detailProfile.gender] : '未填写' }}</dd></div><div><dt>生日</dt><dd>{{ detailProfile.birthday || '未填写' }}</dd></div><div class="profile-wide"><dt>个性签名</dt><dd>{{ detailProfile.bio || '未填写' }}</dd></div><div><dt>邮箱</dt><dd>{{ detailProfile.email || '未填写' }}</dd></div><div><dt>手机号</dt><dd>{{ detailProfile.phone_number || '未填写' }}</dd></div><div class="profile-wide"><dt>地址</dt><dd>{{ detailProfile.address || '未填写' }}</dd></div></dl>
      </template>
      </div><div class="account-dialog-actions"><span class="profile-detail-readonly"><LockKeyhole :size="14" aria-hidden="true" />只读资料</span><button type="button" class="button" @click="closeDetails">关闭</button></div>
    </dialog>
    <dialog ref="dialog" class="auth-dialog" aria-labelledby="user-dialog-title" @close="password = ''">
      <form ref="form" novalidate @submit.prevent="save"><h2 id="user-dialog-title">{{ target ? '重置密码' : '创建普通用户' }}</h2>
        <template v-if="!target"><label>用户名<input v-model="username" name="username" maxlength="32" :disabled="busy"></label><label>显示名称<input v-model="name" name="display_name" maxlength="50" :disabled="busy"></label></template>
        <p v-else>{{ target.display_name }} · {{ target.username }}</p>
        <label>临时密码<input v-model="password" name="password" type="password" autocomplete="new-password" :disabled="busy"></label>
        <p v-if="fieldError" class="auth-error" role="alert">{{ fieldError }}</p>
        <p class="auth-note">首次登录需要修改密码。密码不会在页面中再次展示。</p><p v-if="error" class="auth-error" role="alert">{{ error }}</p>
        <div class="account-menu"><button class="button button-primary" :disabled="busy">{{ target ? '重置密码' : '创建用户' }}</button><button class="button" type="button" :disabled="busy" @click="dialog?.close()">取消</button></div>
      </form>
    </dialog>
  </div>
</template>
