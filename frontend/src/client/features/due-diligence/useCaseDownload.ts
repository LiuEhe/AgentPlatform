import { onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import { errorMessage } from './types'

export function useCaseDownload(caseId: () => string | undefined) {
  const downloading = ref(false)
  const downloadError = ref('')
  let controller: AbortController | undefined
  const urls = new Set<string>()
  function clear() {
    controller?.abort()
    controller = undefined
    downloadError.value = ''
    downloading.value = false
    urls.forEach(url => URL.revokeObjectURL(url))
    urls.clear()
  }
  watch(caseId, clear, { flush: 'sync' })
  onDeactivated(clear)
  onBeforeUnmount(clear)
  async function download(name: string, read: (signal: AbortSignal) => Promise<Blob>) {
    if (downloading.value) return
    const request = new AbortController()
    controller = request
    downloadError.value = ''
    downloading.value = true
    try {
      const blob = await read(request.signal)
      if (request.signal.aborted) return
      const url = URL.createObjectURL(blob)
      urls.add(url)
      const link = document.createElement('a')
      link.href = url
      link.download = name
      document.body.append(link)
      try { link.click() } finally {
        link.remove()
        window.setTimeout(() => { if (urls.delete(url)) URL.revokeObjectURL(url) }, 1000)
      }
    } catch (reason) {
      if (!request.signal.aborted) downloadError.value = errorMessage(reason)
    } finally { if (controller === request) downloading.value = false }
  }
  return { download, downloading, downloadError }
}
