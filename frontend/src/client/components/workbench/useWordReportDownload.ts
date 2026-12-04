import { onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import { ApiError } from '../../../shared/http/client'
import { exportMarkdownToWord } from '../../api/documents'

export function useWordReportDownload(markdown: () => string, title: string) {
  const isDownloading = ref(false)
  const downloadError = ref('')
  const urls = new Set<string>()
  let active: AbortController | undefined

  function clear() {
    active?.abort()
    active = undefined
    isDownloading.value = false
    downloadError.value = ''
  }
  watch(markdown, clear)
  onDeactivated(clear)
  onBeforeUnmount(() => {
    clear()
    urls.forEach(url => URL.revokeObjectURL(url))
    urls.clear()
  })

  async function downloadWord() {
    const content = markdown()
    if (active || !content.trim()) return
    const controller = new AbortController()
    active = controller
    isDownloading.value = true
    downloadError.value = ''
    try {
      const blob = await exportMarkdownToWord(content, title, controller.signal)
      if (controller.signal.aborted) return
      const url = URL.createObjectURL(blob)
      urls.add(url)
      const link = document.createElement('a')
      link.href = url
      link.download = title + '.docx'
      try {
        document.body.append(link)
        link.click()
      } finally {
        link.remove()
        window.setTimeout(() => { if (urls.delete(url)) URL.revokeObjectURL(url) }, 1000)
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        downloadError.value = error instanceof ApiError ? error.message : 'Word 文件下载失败，请稍后重试。'
      }
    } finally {
      if (active === controller) {
        active = undefined
        isDownloading.value = false
      }
    }
  }

  return { isDownloading, downloadError, downloadWord }
}
