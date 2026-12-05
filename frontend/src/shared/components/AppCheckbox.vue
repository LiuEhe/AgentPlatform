<script setup lang="ts">
import { Check } from '@lucide/vue'

const model = defineModel<boolean | string[]>({ required: true })
defineProps<{ value?: string; name?: string; disabled?: boolean }>()
</script>

<template>
  <label class="app-checkbox">
    <input v-model="model" class="visually-hidden" type="checkbox" :name="name" :value="value" :disabled="disabled" />
    <span class="check-mark" aria-hidden="true"><Check :size="13" :stroke-width="3" /></span>
    <span class="check-label"><slot /></span>
  </label>
</template>

<style scoped>
.app-checkbox { display: flex; position: relative; align-items: center; gap: 8px; min-height: 36px; cursor: pointer; }
.check-mark { display: grid; place-items: center; flex: 0 0 17px; width: 17px; height: 17px; border: 1px solid var(--border-hover); border-radius: 4px; background: var(--canvas); }
.check-mark svg { visibility: hidden; }
.check-label { min-width: 0; overflow-wrap: anywhere; }
input:checked + .check-mark { color: var(--on-accent); border-color: var(--accent); background: var(--accent); }
input:checked + .check-mark svg { visibility: visible; }
input:focus-visible + .check-mark { outline: 2px solid var(--accent); outline-offset: 3px; }
.app-checkbox:has(input:disabled) { color: var(--muted); cursor: not-allowed; }
</style>
