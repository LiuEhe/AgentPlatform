import { onMounted, ref, shallowRef } from 'vue'
import type { AdminPage } from './types'
import { useAdminTask } from './useAdminTask'

export function useAdminPage<T>(request: (filters: Record<string, string>, cursor: string | undefined, signal: AbortSignal) => Promise<AdminPage<T>>, initialFilters: Record<string, string> = {}) {
  const task = useAdminTask()
  const items = shallowRef<T[]>([])
  const cursor = ref<string | null>(null)
  let filters = { ...initialFilters }
  let lastLoadWasMore = false

  function load(more = false) {
    if (task.busy.value || (more && !cursor.value)) return
    lastLoadWasMore = more
    return task.run(signal => request(filters, more ? cursor.value! : undefined, signal), page => {
      items.value = more ? [...items.value, ...page.items] : page.items
      cursor.value = page.next_cursor
    })
  }
  function search(next: Record<string, string>) {
    task.cancel()
    filters = { ...next }
    items.value = []
    cursor.value = null
    return load()
  }
  onMounted(() => { void load() })
  return { ...task, items, cursor, load, search, retry: () => load(lastLoadWasMore) }
}
