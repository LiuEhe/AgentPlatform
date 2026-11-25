<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getModelDirectory, type ModelDirectory } from '../../api/models'

const props = defineProps<{ modelValue?: string; review?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const directory = ref<ModelDirectory>()
const loading = ref(false)
const failed = ref(false)
let request: AbortController | undefined
const models = computed(() => directory.value?.models.filter(model => !props.review || model.review) ?? [])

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
  <select v-if="models.length" class="model-select" aria-label="执行模型"
    :value="modelValue" :disabled="disabled"
    @change="emit('update:modelValue', ($event.target as HTMLSelectElement).value)">
    <option v-for="model in models" :key="model.id" :value="model.id">{{ model.label }}</option>
  </select>
  <button v-else-if="failed" class="text-button small" type="button" :disabled="disabled" @click="load">重试加载模型</button>
  <span v-else class="small muted" role="status">{{ loading ? '正在加载模型…' : '暂无可用模型' }}</span>
</template>

<style scoped>
.model-select { max-width: min(230px, 44vw); min-height: 38px; padding: 6px 10px; border: 1px solid var(--border); border-radius: 7px; background: var(--canvas); color: var(--ink); font-size: 13px; text-overflow: ellipsis; }
</style>
