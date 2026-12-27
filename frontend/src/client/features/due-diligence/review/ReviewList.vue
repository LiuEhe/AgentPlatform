<script setup lang="ts" generic="K extends keyof Rows">
import { ref, shallowRef, watch, watchEffect } from 'vue'
import { reviewPage } from '../api'
import { errorMessage, type CaseView } from '../types'
import type { Rows } from './types'
const props = defineProps<{ record: CaseView; kind: K; filters?: Record<string,string> }>()
defineSlots<{ default(props: { rows: Rows[K][] }): unknown }>()
const page = ref(1)
const size = 12
const total = ref(0)
const retry = ref(0)
const error = ref('')
const rows = shallowRef<Rows[K][]>()
watch(() => [props.kind, props.filters], () => { page.value = 1 }, { deep: true })
watchEffect(cleanup => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  void retry.value
  rows.value = undefined
  error.value = ''
  const { record, kind, filters } = props
  const revision = record.revision
  reviewPage<Rows[K]>(record, { ...filters, kind, size, page: page.value }, controller.signal).then(data => {
    if (controller.signal.aborted) return
    if (revision !== data.revision) { error.value = '材料已更新，请刷新后核对。'; return }
    total.value = data.total
    if (page.value > 1 && !data.items.length) { page.value--; return }
    rows.value = data.items
  }).catch(e => { if (!controller.signal.aborted) error.value = errorMessage(e) })
})
</script>
<template>
  <p v-if="error" role="alert" class="field-error">{{ error }} <button class="text-button" @click="retry++">重试</button></p>
  <p v-else-if="!rows" role="status" class="muted">正在读取依据…</p>
  <p v-else-if="!rows.length" class="muted">当前范围没有可用记录。</p>
  <template v-else>
    <slot :rows="rows" />
    <div v-if="total>size" class="dd-actions">
      <button class="button" :disabled="page===1" @click="page--">上一页</button>
      {{ page }} / {{ Math.ceil(total/size) }} · {{ total }} 条
      <button class="button" :disabled="page*size>=total" @click="page++">下一页</button>
    </div>
  </template>
</template>
