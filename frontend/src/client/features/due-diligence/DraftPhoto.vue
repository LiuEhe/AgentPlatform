<script setup lang="ts">
import { ref, watch } from 'vue'
import { original } from './api'
import { imageAccept } from './types'
const props = defineProps<{ id: string; value?: string; label: string; disabled: boolean }>()
const emit = defineEmits<{ photo: [file: File]; clear: [] }>()
const src = ref('')
const failed = ref(false)
const picker = ref<HTMLInputElement>()
watch(() => [props.id, props.value], async (_, __, cleanup) => {
  failed.value = false
  src.value = ''
  if (!props.value) return
  const request = new AbortController()
  cleanup(() => { request.abort(); if (src.value) URL.revokeObjectURL(src.value) })
  try {
    const data = await original(props.id, props.value, request.signal)
    if (!request.signal.aborted) src.value = URL.createObjectURL(data)
  } catch { if (!request.signal.aborted) failed.value = true }
}, { immediate: true })
function pick() {
  const file = picker.value?.files?.[0]
  if (file) emit('photo', file)
  if (picker.value) picker.value.value = ''
}
</script>
<template>
  <div class="dd-photo">
    <img v-if="src" :src="src" :alt="label" @error="failed = true" />
    <span v-if="failed" class="field-error">照片加载失败</span>
    <input ref="picker" type="file" hidden :accept="imageAccept" @change="pick" />
    <button class="button" :disabled="disabled" @click="picker?.click()">{{ value ? '替换' : '添加' }}{{ label }}</button>
    <button v-if="value" class="text-button" :disabled="disabled" @click="$emit('clear')">移除照片</button>
  </div>
</template>
