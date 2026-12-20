<script setup lang="ts">
import { Check } from '@lucide/vue'

defineProps<{ steps: readonly string[]; current: number; label: string; navigate?: (index: number) => void }>()
</script>

<template>
  <ol class="workbench-steps" :aria-label="label">
    <li v-for="(step, index) in steps" :key="step" :aria-current="index === current ? 'step' : undefined"
      :class="{ 'step-done': index < current }">
      <span class="step-number" aria-hidden="true"><Check v-if="index < current" :size="14" /><template v-else>{{ index + 1 }}</template></span>
      <button v-if="navigate" class="step-target" type="button" @click="navigate(index)">{{ step }}</button>
      <template v-else>{{ step }}</template>
    </li>
  </ol>
</template>

<style scoped>
.workbench-steps { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); list-style: none; margin: 0 0 4px; padding: 0; border: 1px solid var(--border); border-radius: 9px; background: var(--surface); overflow: hidden; }
.step-target { padding: 0; border: 0; color: inherit; font: inherit; background: transparent; cursor: pointer; }
.step-target::after { content: ''; position: absolute; inset: 0; }
.workbench-steps li:has(.step-target:hover) { background: var(--accent-soft); }
.workbench-steps li { position: relative; min-height: 48px; display: flex; align-items: center; gap: 8px; padding: 6px 13px; border-bottom: 2px solid transparent; color: var(--muted); font-size: 13px; }
.workbench-steps li + li { border-left: 1px solid var(--border); }
.workbench-steps li[aria-current='step'] { border-bottom-color: var(--accent); background: var(--accent-soft); color: var(--accent-ink); font-weight: 700; }
.step-number { width: 23px; height: 23px; flex: 0 0 23px; border: 1px solid var(--border); border-radius: 50%; display: grid; place-items: center; font-size: 11px; }
.step-done .step-number { background: var(--success-soft); color: var(--success); border-color: transparent; }
.workbench-steps li[aria-current='step'] .step-number { background: var(--accent); color: var(--on-accent); border-color: transparent; }
@media (max-width: 650px) {
  .workbench-steps li { padding: 5px; font-size: 11px; gap: 4px; }
  .step-number { width: 20px; height: 20px; flex-basis: 20px; }
}
</style>
