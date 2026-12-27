<script setup lang="ts">
import { ref } from 'vue'
import type { CaseView, Material } from '../types'
import type { Reference } from './types'
import CaseDialog from '../CaseDialog.vue'
import MaterialPreview from '../MaterialPreview.vue'
import ReviewList from './ReviewList.vue'
defineOptions({name:"ReviewReferences"})
const props = defineProps<{ record: CaseView; target?: string; validation?: boolean }>()
const preview = ref<{material: Material; locator: string}>()
function open(r: Reference) {
  const material = props.record.materials.find(m => m.id === r.material_id)
  if (material) preview.value = { material, locator: r.locator }
}
</script>
<template>
  <ReviewList v-slot="{ rows }" :record="record" :kind="validation ? 'validation_evidence' : 'basic_evidence'" :filters="target ? {id:target} : undefined">
    <div v-for="r in rows" :key="r.id" class="dd-card">
      <button class="text-button" @click="open(r)">{{ r.file }} · {{ r.locator }}</button>
      <p class="small">{{ r.text }} <span v-if="r.eligible===false" class="muted"> · 未采用</span></p>
    </div>
  </ReviewList>
  <CaseDialog v-if="preview" wide title="核对原件" @close="preview=undefined">
    <MaterialPreview :case-id="record.id" :material="preview.material" :locator="preview.locator" />
  </CaseDialog>
</template>
