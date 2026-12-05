<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { X } from '@lucide/vue'

defineProps<{ title: string; wide?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const titleId = useId()
const dialog = ref<HTMLDialogElement>()
let trigger: HTMLElement | null = null
onMounted(() => {
  trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  dialog.value?.showModal()
})
onBeforeUnmount(() => {
  dialog.value?.close()
  void nextTick(() => { if (trigger?.isConnected) trigger.focus() })
})
</script>

<template>
  <dialog ref="dialog" class="dd-dialog" :class="{ 'dd-dialog-wide': wide }" :aria-labelledby="titleId" @cancel.prevent="emit('close')">
    <header class="dd-card-title"><h2 :id="titleId">{{ title }}</h2>
      <button class="icon-button" type="button" aria-label="关闭弹窗" @click="emit('close')"><X :size="18" aria-hidden="true" /></button>
    </header>
    <div class="dd-dialog-body"><slot /></div>
  </dialog>
</template>
