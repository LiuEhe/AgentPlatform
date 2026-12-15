<script setup lang="ts">
import { computed } from 'vue'
import { fieldLabel, type Evidence } from './types'

const props = defineProps<{ evidence: Evidence[] }>()
const fields = computed(() => props.evidence.flatMap(item => {
  const key = item.field_key || item.source_field
  return key && item.value ? [{ id: item.evidence_id, label: fieldLabel(key), value: item.value, locator: item.locator }] : []
}))
</script>

<template>
  <details v-if="fields.length" class="dd-read-fields">
    <summary class="disclosure-label">本轮已提取字段（{{ fields.length }}）</summary>
    <dl v-for="item in fields" :key="item.id">
      <dt>{{ item.label }} <small class="muted">{{ item.locator }}</small></dt><dd>{{ item.value }}</dd>
    </dl>
  </details>
</template>
