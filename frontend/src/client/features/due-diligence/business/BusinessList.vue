<script setup lang="ts" generic="K extends keyof Rows">
import { ref, shallowRef, watchEffect } from 'vue'
import { businessPage } from '../api'
import { errorMessage, type CaseView } from '../types'
import type { Rows } from './types'
const props = defineProps<{ record: CaseView; kind: K; source?: string; contract?: string; unassigned?: boolean; size?: number }>()
defineSlots<{ default(props: { rows: Rows[K][] }): unknown }>()
const page = ref(1)
const search = ref('')
const term = ref('')
const key = ref(0)
const total = ref(0)
const rows = shallowRef<Rows[K][]>([])
const error = ref('')
const ready = ref(false)
function filter() {
  term.value = search.value.trim()
  page.value = 1
  key.value++
}
watchEffect(cleanup => {
  const request = new AbortController()
  cleanup(() => request.abort())
  ready.value = false
  error.value = ''
  const { record, kind, contract, source, unassigned, size } = props
  const revision = record.revision
  void key.value
  businessPage<Rows[K]>(record, { kind, page: page.value, size: size ?? 12, search: term.value,
    source_id: source || undefined, contract_id: contract || undefined, unassigned }, request.signal).then(data => {
    if (request.signal.aborted) return
    if (data.revision !== revision) { error.value = '案件已更新，请刷新后重新核对。'; return }
    total.value = data.total
    rows.value = data.items
    ready.value = true
  }).catch(reason => { if (!request.signal.aborted) error.value = errorMessage(reason) })
})
</script>
<template>
  <div class="dd-stack list">
    <form class="dd-actions" @submit.prevent="filter">
      <input v-model="search" aria-label="筛选经营记录" placeholder="编号、对手或关键词" maxlength="100" />
      <button class="button" type="submit">查询</button>
      <span v-if="ready" class="small muted">{{ total }} 条</span>
      <template v-if="total > (size ?? 12)">
        <button class="text-button" type="button" :disabled="page === 1 || !ready" @click="page--">上一页</button>
        {{ page }} / {{ Math.ceil(total / (size ?? 12)) }}
        <button class="text-button" type="button" :disabled="page * (size ?? 12) >= total || !ready" @click="page++">下一页</button>
      </template>
    </form>
    <p v-if="error" class="field-error" role="alert">{{ error }} <button class="text-button" @click="key++">重试</button></p>
    <p v-else-if="!ready" role="status" class="muted">正在核对经营记录…</p>
    <p v-else-if="!rows.length" class="muted">当前范围没有匹配记录。</p>
    <slot v-else :rows="rows" />
  </div>
</template>
<style scoped>
.list { min-width:0; }
input { max-width:100%; min-width:0; border:1px solid var(--border); border-radius:6px; padding:7px 10px; color:inherit; background:var(--surface); }
</style>
