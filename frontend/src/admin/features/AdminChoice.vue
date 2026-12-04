<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronDown } from '@lucide/vue'

const props = defineProps<{ label: string; modelValue: string; options: { value: string; label: string }[]; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const panel = ref<HTMLDetailsElement>()
const selected = computed(() => props.options.find(option => option.value === props.modelValue)?.label ?? '请选择')
function close(focus = false) {
  if (!panel.value?.open) return
  panel.value.open = false
  if (focus) panel.value.querySelector('summary')?.focus()
}
function choose(value: string) {
  emit('update:modelValue', value)
  close(true)
}
</script>

<template>
  <div class="admin-field">
    <span>{{ label }}</span>
    <span v-if="disabled" class="admin-control admin-control-static">{{ selected }}</span>
    <details v-else ref="panel" class="admin-choice" @focusout="event => { if (!panel?.contains(event.relatedTarget as Node | null)) close() }" @keydown.esc.stop.prevent="close(true)">
      <summary class="admin-control" :aria-label="label + '：' + selected">{{ selected }} <ChevronDown :size="15" aria-hidden="true" /></summary>
      <div class="admin-options" role="group" :aria-label="label">
        <button v-for="option in options" :key="option.value" type="button" :aria-pressed="modelValue === option.value" @click="choose(option.value)">{{ option.label }}</button>
      </div>
    </details>
  </div>
</template>
