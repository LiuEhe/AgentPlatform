<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useAuth } from '../../../shared/identity/useAuth'
import { passwordLengthError, useAuthFormValidation } from './useAuthFormValidation'
const auth = useAuth(), router = useRouter()
const username = ref(''), password = ref(''), error = ref(''), busy = ref(false)
const { issue, feedbackId, validate, clear, fieldError } = useAuthFormValidation()
async function submit() {
  if (busy.value) return
  error.value = ''
  if (!validate({ username: username.value.trim() ? '' : '请输入用户名。', password: passwordLengthError(password.value) })) return
  busy.value = true
  try {
    await auth.login({ username: username.value, password: password.value })
    password.value = ''
    if (auth.capture()) await router.replace(auth.phase.value === 'password-required' ? '/account/password' : '/agents')
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '登录失败，请重试。' }
  finally { password.value = ''; busy.value = false }
}
</script>
<template>
  <form ref="form" class="auth-card" novalidate @input="clear" @submit.prevent="submit">
    <h2>欢迎回来</h2><p class="muted">登录以继续你的工作。</p>
    <label>用户名<input v-model="username" name="username" required maxlength="32" autocomplete="username" placeholder="输入用户名" :disabled="busy" v-bind="fieldError('username')"></label>
    <label>密码<input v-model="password" name="password" required type="password" minlength="6" maxlength="20" autocomplete="current-password" placeholder="6–20 个字符" :disabled="busy" v-bind="fieldError('password')"></label>
    <p v-if="issue || error" :id="feedbackId" class="auth-error" role="alert">{{ issue?.[1] || error }}</p>
    <button class="button button-primary auth-submit" :disabled="busy">{{ busy ? '正在登录…' : '登录' }}</button>
    <p class="auth-note">还没有账号？ <RouterLink to="/register">创建账号</RouterLink></p>
  </form>
</template>
