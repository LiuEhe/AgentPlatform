<script lang="ts">
import { ref } from 'vue'

type Theme = 'light' | 'dark'
const theme = ref<Theme>(typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light')
</script>

<script setup lang="ts">
import { Moon, Sun } from '@lucide/vue'

function selectTheme(next: Theme) {
  theme.value = next
  document.documentElement.dataset.theme = next
  const background = getComputedStyle(document.documentElement).getPropertyValue('--canvas').trim()
  if (background) document.querySelector('meta[name="theme-color"]')?.setAttribute('content', background)
  try { localStorage.setItem('agent-platform-theme', next) } catch { /* 本页仍可切换外观。 */ }
}
</script>

<template>
  <div class="theme-switcher" role="group" aria-label="外观主题">
    <button type="button" aria-label="浅色主题" :aria-pressed="theme === 'light'" @click="selectTheme('light')">
      <Sun :size="15" aria-hidden="true" /><span>浅色</span>
    </button>
    <button type="button" aria-label="黑夜主题" :aria-pressed="theme === 'dark'" @click="selectTheme('dark')">
      <Moon :size="15" aria-hidden="true" /><span>黑夜</span>
    </button>
  </div>
</template>

<style scoped>
.theme-switcher { display: inline-flex; align-items: center; gap: 2px; flex-shrink: 0; padding: 3px; border: 1px solid var(--border); border-radius: 999px; background: var(--sidebar); }
.theme-switcher button { min-width: 64px; min-height: 32px; display: flex; justify-content: center; align-items: center; gap: 5px; padding: 0 9px; border: 1px solid transparent; border-radius: 999px; color: var(--muted); font-size: 12px; white-space: nowrap; }
.theme-switcher button:hover { color: var(--ink); }
.theme-switcher button[aria-pressed='true'] { color: var(--ink); font-weight: 600; background: var(--surface); border-color: var(--border); }
.theme-switcher button:focus-visible { outline-offset: 1px; }
@media (max-width: 480px) {
  .theme-switcher button { min-width: 34px; padding: 0 5px; }
  .theme-switcher span { display: none; }
}
</style>
