<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getModelDirectory, type ModelDirectory } from '../../api/models'

const props = defineProps<{ modelValue?: string; review?: boolean; disabled?: boolean; custom?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const directory = ref<ModelDirectory>()
const loading = ref(false)
const failed = ref(false)
let request: AbortController | undefined
const models = computed(() => directory.value?.models.filter(model => !props.review || model.review) ?? [])
const label = computed(() => models.value.find(model => model.id === props.modelValue)?.label ?? '执行模型')
const picker = ref<HTMLDetailsElement>()

function close(restore = false) {
  if (!picker.value?.open) return
  picker.value.open = false
  if (restore) picker.value.querySelector('summary')?.focus()
}
function choose(id: string) { emit('update:modelValue', id); close(true) }
function onBlur(event: FocusEvent) {
  if (!picker.value?.contains(event.relatedTarget as Node | null)) close()
}

async function load() {
  const controller = new AbortController()
  request?.abort()
  request = controller
  failed.value = false
  loading.value = true
  try {
    const result = await getModelDirectory(controller.signal)
    if (controller.signal.aborted) return
    directory.value = result
    if (result.default_model_id && !models.value.some(model => model.id === props.modelValue)) {
      emit('update:modelValue', result.default_model_id)
    }
  } catch {
    if (!controller.signal.aborted) failed.value = true
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <details v-if="custom && models.length && !disabled" ref="picker" class="model-picker" @focusout="onBlur" @keydown.esc.stop.prevent="close(true)">
    <summary class="button" :aria-label="`执行模型：${label}`">{{ label }} <span aria-hidden="true">⌄</span></summary>
    <fieldset><legend class="visually-hidden">执行模型</legend>
      <button v-for="model in models" :key="model.id" type="button" :aria-pressed="model.id === modelValue" @click="choose(model.id)">{{ model.label }}</button>
    </fieldset>
  </details>
  <span v-else-if="custom && models.length" class="muted small">{{ label }}</span>
  <select v-else-if="models.length" class="model-select" aria-label="执行模型"
    :value="modelValue" :disabled="disabled"
    @change="emit('update:modelValue', ($event.target as HTMLSelectElement).value)">
    <option v-for="model in models" :key="model.id" :value="model.id">{{ model.label }}</option>
  </select>
  <button v-else-if="failed" class="text-button small" type="button" :disabled="disabled" @click="load">重试加载模型</button>
  <span v-else class="small muted" role="status">{{ loading ? '正在加载模型…' : '暂无可用模型' }}</span>
</template>

<style scoped>
.model-select { max-width: min(230px, 44vw); min-height: 38px; padding: 6px 10px; border: 1px solid var(--border); border-radius: 7px; background: var(--canvas); color: var(--ink); font-size: 13px; text-overflow: ellipsis; }
.model-picker { position: relative; min-width: 0; }
.model-picker summary { cursor: pointer; max-width: min(240px, 72vw); white-space: normal; overflow-wrap: anywhere; }
.model-picker summary::marker { content: ''; }
.model-picker summary::-webkit-details-marker { display: none; }
.model-picker summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.model-picker fieldset { position: absolute; z-index: 2; bottom: calc(100% + 6px); inset-inline-end: 0; width: min(240px, 76vw); max-height: 200px; overflow: auto; margin: 0; padding: 4px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); }
.model-picker fieldset button { display: block; width: 100%; min-height: 36px; padding: 7px 9px; border-radius: 5px; text-align: left; overflow-wrap: anywhere; }
.model-picker fieldset button:hover { background: var(--sidebar); }
.model-picker fieldset button[aria-pressed='true'] { color: var(--accent-ink); background: var(--accent-soft); }
.model-picker fieldset button:focus-visible { outline-offset: -2px; }
</style>
