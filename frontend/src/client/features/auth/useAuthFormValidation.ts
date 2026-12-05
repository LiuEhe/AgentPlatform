import { nextTick, ref, useId, useTemplateRef } from 'vue'

export function passwordLengthError(value: string) {
  const length = Array.from(value).length
  return length < 6 || length > 20 ? '密码长度须为 6 至 20 个字符。' : ''
}

export function useAuthFormValidation() {
  const form = useTemplateRef<HTMLFormElement>('form')
  const issue = ref<[name: string, message: string]>()
  const feedbackId = useId()
  function validate(messages: Record<string, string>) {
    issue.value = Object.entries(messages).find(([, message]) => message)
    const name = issue.value?.[0]
    if (!name) return true
    void nextTick(() => form.value?.querySelector<HTMLInputElement>(`input[name="${name}"]`)?.focus())
    return false
  }
  function clear(event: Event) {
    if ((event.target as HTMLInputElement).name === issue.value?.[0]) issue.value = undefined
  }
  function fieldError(name: string) {
    return issue.value?.[0] === name ? { 'aria-invalid': true, 'aria-describedby': feedbackId } : {}
  }
  return { issue, feedbackId, validate, clear, fieldError }
}
