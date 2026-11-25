<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { X } from '@lucide/vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { previewSessionFile } from '../../api/conversations'
import type { FileView } from './types'

const props = defineProps<{ sessionId: string; file: FileView }>()
const emit = defineEmits<{ close: [] }>()
const title = useId()
const dialog = ref<HTMLDialogElement>()
const content = ref('')
const loading = ref(false)
const error = ref('')
const rendered = computed(() => DOMPurify.sanitize(marked.parse(content.value, { async: false }), {
  FORBID_TAGS: ['img', 'a', 'iframe', 'form', 'style', 'svg', 'math', 'video', 'audio'],
  FORBID_ATTR: ['style', 'src', 'srcset'],
}))
let request: AbortController | undefined
let trigger: HTMLElement | null = null

async function load() {
  request?.abort()
  const controller = new AbortController()
  request = controller
  loading.value = true
  error.value = ''
  try {
    const result = await previewSessionFile(props.sessionId, props.file.file_id, controller.signal)
    if (!controller.signal.aborted) content.value = result
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '无法预览附件'
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

onMounted(() => {
  trigger = document.activeElement as HTMLElement | null
  dialog.value?.showModal()
  void load()
})
onBeforeUnmount(() => {
  request?.abort()
  dialog.value?.close()
  if (trigger?.isConnected) trigger.focus()
})
</script>

<template>
  <dialog ref="dialog" class="attachment-preview" :aria-labelledby="title" @close="emit('close')" @cancel.prevent="emit('close')">
    <header class="attachment-preview-header">
      <div>
        <h2 :id="title">{{ file.original_name }}</h2>
        <p class="muted small">解析预览<span v-if="file.pdf"> · 共 {{ file.pdf.page_count }} 页</span></p>
      </div>
      <button class="icon-button" type="button" aria-label="关闭预览" autofocus @click="emit('close')"><X :size="20" aria-hidden="true" /></button>
    </header>
    <div class="attachment-preview-content">
      <p v-if="loading" role="status">正在读取预览…</p>
      <div v-else-if="error" role="alert">
        <p>{{ error }}</p>
        <button class="text-button" type="button" @click="load">重试</button>
      </div>
      <div v-else class="markdown-content" v-html="rendered"></div>
    </div>
  </dialog>
</template>
