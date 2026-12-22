<script setup lang="ts">
const active = defineModel<string>({ required: true })
const props = defineProps<{ items: string[]; label: string; secondary?: boolean }>()
function move(event: KeyboardEvent, index: number) {
  const n = props.items.length
  const positions: Record<string, number> = { ArrowLeft: (index + n - 1) % n, ArrowRight: (index + 1) % n, Home: 0, End: n - 1 }
  const next = positions[event.key]
  if (next === undefined) return
  event.preventDefault()
  active.value = props.items[next]!
  const parent = (event.target as HTMLElement).parentElement
  parent?.querySelectorAll('button')[next]?.focus()
}
</script>
<template>
  <div role="tablist" :aria-label="label" :class="{ secondary }">
    <button v-for="(name, i) in items" :key="name" role="tab" :aria-selected="active === name" :tabindex="active === name ? 0 : -1"
      @click="active = name" @keydown="move($event, i)">{{ name }}</button>
  </div>
</template>
<style scoped>
div { display: flex; gap: 24px; overflow-x: auto; border-bottom: 1px solid var(--border); }
button { padding: 10px 2px; white-space: nowrap; color: var(--muted); border-bottom: 2px solid transparent; }
button[aria-selected=true] { border-color: var(--accent); color: var(--accent-ink); font-weight: 600; }
button:focus-visible { outline-offset: -3px; }
.secondary { border: none; gap: 4px; }
.secondary button { border: none; border-radius: 6px; padding: 8px 14px; font-size: 14px; }
.secondary button[aria-selected=true] { background: var(--selection); }
</style>
