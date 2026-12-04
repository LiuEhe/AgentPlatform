<script setup lang="ts">
import { LoaderCircle, RefreshCw, Shield, ShieldAlert } from '@lucide/vue'
import { RouterLink } from 'vue-router'

defineProps<{ checking: boolean }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <section class="verification-stage" aria-labelledby="verification-title">
    <div class="verification-card">
      <div class="verification-content">
        <p class="verification-label">账户验证</p>
        <div role="status">
          <h1 id="verification-title">{{ checking ? '正在确认登录状态' : '暂时无法确认登录状态' }}</h1>
          <p class="verification-description">{{ checking ? '确认后即可继续工作。' : '请重新确认登录状态，或前往登录。' }}</p>
        </div>
        <div class="verification-actions">
          <button class="button button-primary" type="button" :disabled="checking" @click="$emit('retry')">
            <LoaderCircle v-if="checking" class="spin" :size="16" aria-hidden="true" />
            <RefreshCw v-else :size="16" aria-hidden="true" />
            {{ checking ? '正在确认' : '重新确认' }}
          </button>
          <RouterLink to="/login" class="text-button">前往登录</RouterLink>
        </div>
      </div>
      <div class="verification-scene" aria-hidden="true">
        <span class="verification-orbit">
          <span class="verification-shield">
            <Shield v-if="checking" :size="30" :stroke-width="1.4" />
            <ShieldAlert v-else :size="30" :stroke-width="1.4" />
          </span>
        </span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.verification-stage { min-height: calc(100dvh - 88px); display: grid; place-items: center; padding: 40px 24px 70px; }
.verification-card { display: grid; grid-template-columns: minmax(0, 1fr) 168px; align-items: stretch; gap: 24px; width: min(100%, 634px); padding: 22px; border: 1px solid var(--border); border-radius: 20px; background: var(--surface); box-shadow: 0 18px 44px var(--shadow); }
.verification-content { min-width: 0; padding: 12px 3px 12px 10px; }
.verification-label { margin-bottom: 12px; color: var(--accent-ink); font-size: 12px; font-weight: 600; }
.verification-content h1 { font-size: clamp(23px, 4vw, 30px); line-height: 1.45; }
.verification-description { margin-top: 9px; color: var(--muted); font-size: 13px; }
.verification-actions { display: flex; align-items: center; gap: 18px; flex-wrap: wrap; margin-top: 26px; }
.verification-actions .text-button { color: var(--ink); }
.verification-actions .text-button:hover { color: var(--accent); }
.verification-scene { display: grid; place-items: center; min-height: 196px; border-radius: 14px; background: var(--sidebar); }
.verification-orbit { position: relative; display: grid; place-items: center; width: 134px; height: 134px; border: 1px solid var(--border); border-radius: 50%; }
.verification-orbit::before { content: ''; position: absolute; inset: 15px; border: 1px solid var(--border); border-radius: 50%; }
.verification-orbit::after { content: ''; position: absolute; top: 23px; right: 13px; width: 7px; height: 7px; border-radius: 50%; background: var(--accent); }
.verification-shield { z-index: 1; display: grid; place-items: center; width: 60px; height: 60px; border: 1px solid var(--border); border-radius: 50%; color: var(--accent); background: var(--surface); }
@media (max-width: 560px) {
  .verification-stage { min-height: calc(100dvh - 76px); padding: 32px 16px 56px; }
  .verification-card { grid-template-columns: minmax(0, 1fr); padding: 21px; }
  .verification-content { padding: 4px 0; }
  .verification-scene { display: none; }
}
</style>
