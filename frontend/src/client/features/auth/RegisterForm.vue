<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { authApi } from '../../../shared/identity/authApi'
import { useAuth } from '../../../shared/identity/useAuth'
import { passwordLengthError, useAuthFormValidation } from './useAuthFormValidation'
const auth = useAuth()
const username = ref(''), displayName = ref(''), password = ref(''), error = ref(''), busy = ref(false), success = ref(false)
const { issue, feedbackId, validate, clear, fieldError } = useAuthFormValidation()
let mounted = true
onBeforeUnmount(() => { mounted = false; password.value = '' })
async function submit() {
  if (busy.value) return
  error.value = ''
  if (!validate({
    username: /^[A-Za-z][A-Za-z0-9_]{2,31}$/.test(username.value.trim()) ? '' : '用户名须为 3 至 32 位字母、数字或下划线，并以字母开头。',
    display_name: displayName.value.trim() ? '' : '请输入显示名称。',
    password: passwordLengthError(password.value),
  })) return
  const epoch = auth.epoch.value
  busy.value = true
  try {
    await authApi.register({ username: username.value, display_name: displayName.value, password: password.value })
    if (mounted && epoch === auth.epoch.value) success.value = true
  } catch (reason) { if (mounted && epoch === auth.epoch.value) error.value = reason instanceof Error ? reason.message : '注册失败，请重试。' }
  finally { password.value = ''; busy.value = false }
}
</script>
<template>
  <form ref="form" class="auth-card" novalidate @input="clear" @submit.prevent="submit">
    <h2>创建账号</h2><p class="muted">设置你的用户名和密码。</p>
    <template v-if="!success">
      <label>用户名<input v-model="username" name="username" required minlength="3" maxlength="32" autocomplete="username" placeholder="3–32 位字母、数字或下划线" :disabled="busy" v-bind="fieldError('username')"></label>
      <label>显示名称<input v-model="displayName" name="display_name" required maxlength="50" autocomplete="nickname" placeholder="希望如何称呼你" :disabled="busy" v-bind="fieldError('display_name')"></label>
      <label>密码<input v-model="password" name="password" required type="password" minlength="6" maxlength="20" autocomplete="new-password" placeholder="6–20 个字符" :disabled="busy" v-bind="fieldError('password')"></label>
      <p v-if="issue || error" :id="feedbackId" class="auth-error" role="alert">{{ issue?.[1] || error }}</p>
      <button class="button button-primary auth-submit" :disabled="busy">{{ busy ? '正在创建…' : '创建账号' }}</button>
    </template>
    <p v-else class="auth-success" role="status">账号已创建。{{ auth.user.value ? '当前登录保持不变；如需使用新账号，请先退出。' : '请使用新账号登录。' }}</p>
    <p class="auth-note">{{ success ? '开始使用' : '已有账号？' }} <RouterLink to="/login">去登录</RouterLink></p>
  </form>
</template>
