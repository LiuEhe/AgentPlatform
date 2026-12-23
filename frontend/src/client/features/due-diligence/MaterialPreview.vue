<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import * as api from './api'
import { errorMessage, isMaterialImage, type Material, type Preview } from './types'

const props = defineProps<{ caseId: string; material: Material; locator?: string }>()
const preview = ref<Preview>()
const blocks = computed(() => {
  const all = preview.value?.blocks ?? []
  const locator = props.locator
  if (!locator) return all
  const exact = all.find(b => b.locator === locator)
  if (exact) return [exact]
  const match = /^(.*) 行 (\d+)$/.exec(locator)
  if (!match) return []
  const block = all.find(b => b.locator === match[1])
  const text = block?.text.split(/\r\n?|\n/)[Number(match[2]) - 1]
  return text ? [{ locator, text }] : []
})
const image = ref('')
const error = ref('')
let controller: AbortController | undefined

function clear() {
  controller?.abort()
  if (image.value) URL.revokeObjectURL(image.value)
  image.value = ''
  preview.value = undefined
  error.value = ''
}
async function load() {
  clear()
  const request = new AbortController()
  controller = request
  const { caseId, material } = props
  try {
    if (isMaterialImage(material.suffix)) {
      const blob = await api.original(caseId, material.id, request.signal)
      if (!request.signal.aborted) image.value = URL.createObjectURL(new Blob([blob], { type: material.suffix === 'png' ? 'image/png' : 'image/jpeg' }))
    } else {
      const result = await api.previewMaterial(caseId, material.id, request.signal)
      if (!request.signal.aborted) preview.value = result
    }
  } catch (reason) {
    if (!request.signal.aborted) error.value = errorMessage(reason)
  }
}
watch(() => [props.caseId, props.material.id, props.material.status], load, { immediate: true })
onBeforeUnmount(clear)
</script>

<template>
  <div class="dd-material-preview">
    <p v-if="error" class="field-error" role="alert">{{ error }} <button type="button" class="text-button" @click="load">重试预览</button></p>
    <template v-else-if="isMaterialImage(material.suffix)">
      <div v-if="image" class="dd-image-frame">
        <img class="dd-original-image" :src="image" :alt="material.file_name" @error="error = '无法显示图像原件，请下载查看。'" />
      </div>
      <p v-else class="muted" role="status">正在读取原图…</p>
    </template>
    <template v-else-if="preview">
      <div v-if="blocks.length" class="dd-preview-blocks"><p v-for="(block, index) in blocks" :key="index" class="dd-text"><b>{{ block.locator }}</b><br />{{ block.text }}</p></div>
      <p v-else-if="locator" class="muted">未定位到该笔交易，请在材料列表查看原件。</p>
      <p v-else class="muted">这份材料没有可显示的文字，请下载原件查看。</p>
    </template>
    <p v-else class="muted" role="status">正在读取材料…</p>
  </div>
</template>
