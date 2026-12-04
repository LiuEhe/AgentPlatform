import { onBeforeUnmount, ref } from 'vue'
import { ApiError } from '../../shared/http/client'
import { useAuth } from '../../shared/identity/useAuth'

export function adminError(reason: unknown) {
  if (reason instanceof ApiError) return reason.requestId
    ? reason.message + '（请求 ID ' + reason.requestId + '）'
    : reason.message
  return '操作暂时无法完成，请重试。'
}

const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
})
export function formatAdminTime(value: string | null) {
  return value ? dateFormat.format(new Date(value)) : '—'
}

export function useAdminTask() {
  const auth = useAuth()
  const busy = ref(false)
  const error = ref('')
  let controller: AbortController | undefined

  function cancel() {
    controller?.abort()
    controller = undefined
    busy.value = false
  }
  onBeforeUnmount(cancel)

  async function run<T>(request: (signal: AbortSignal) => Promise<T>, receive: (value: T) => void) {
    if (busy.value) return
    const ticket = auth.captureAdmin()
    if (!ticket) return
    const pending = new AbortController()
    controller = pending
    error.value = ''
    busy.value = true
    try {
      const value = await request(pending.signal)
      if (controller === pending && auth.isCurrent(ticket)) receive(value)
    } catch (reason) {
      if (controller === pending && auth.isCurrent(ticket)) error.value = adminError(reason)
    } finally {
      if (controller === pending) { busy.value = false; controller = undefined }
    }
  }
  return { busy, error, run, cancel }
}
