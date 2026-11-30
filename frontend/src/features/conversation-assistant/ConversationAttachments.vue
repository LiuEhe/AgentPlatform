<script setup lang="ts">
import { computed } from 'vue'
import { FileText, LoaderCircle, X } from '@lucide/vue'
import type { FileView } from './types'
const props = withDefaults(defineProps<{
  files: FileView[]; selectedIds: string[]; uploading?: boolean; disabled?: boolean; readonly?: boolean
}>(), { uploading: false, disabled: false, readonly: false })
const emit = defineEmits<{ 'update:selectedIds': [value: string[]]; preview: [file: FileView] }>()
const selected = computed<FileView[]>(() => props.selectedIds.map(id => props.files.find(document => document.file_id === id) ??
  { file_id: id, original_name: '已附加文档', size_bytes: 0, content_chars: 0, created_at: '' }))
function remove(id: string) {
  emit('update:selectedIds', props.selectedIds.filter(item => item !== id))
}
</script>

<template>
  <div v-if="selected.length || uploading" class="attachment-list" :aria-label="readonly ? '消息中的文件' : '待发送文件'">
    <div v-for="file in selected" :key="file.file_id" class="attachment-card">
      <button class="attachment-open" type="button" :aria-label="'预览 ' + file.original_name" @click="emit('preview', file)">
        <FileText :size="20" aria-hidden="true" />
        <span class="attachment-name" :title="file.original_name">{{ file.original_name }}</span>
      </button>
      <span v-if="file.original_name.includes('.')" class="attachment-format">{{ file.original_name.split('.').at(-1)?.toUpperCase() }}</span>
      <span v-if="file.pdf?.ocr_pages.length" class="attachment-format">OCR · {{ file.pdf.ocr_pages.length }} 页</span>
      <span v-if="file.pdf?.unreadable_pages.length" class="attachment-warning">第 {{ file.pdf.unreadable_pages.join('、') }} 页待核验</span>
      <button v-if="!readonly" class="icon-button" type="button" :disabled="disabled" :aria-label="'移除文件 ' + file.original_name" @click="remove(file.file_id)"><X :size="16" aria-hidden="true" /></button>
      <slot name="file-details" :file="file" />
    </div>
    <span v-if="uploading" class="uploading" role="status"><LoaderCircle class="spin" :size="17" aria-hidden="true" />正在读取文档…</span>
  </div>
</template>
