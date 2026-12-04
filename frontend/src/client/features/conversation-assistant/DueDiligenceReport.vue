<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { X } from '@lucide/vue'
import DOMPurify from 'dompurify'
import { marked } from 'marked'

const props = defineProps<{ markdown: string }>()
const id = useId()
const paper = ref<HTMLElement>()
const dialog = ref<HTMLDialogElement>()
const selectedEvidence = ref<{ id: string; details: string }>()
const rendered = computed(() => {
  const fragment = DOMPurify.sanitize(marked.parse(props.markdown, { async: false }), {
    RETURN_DOM_FRAGMENT: true, USE_PROFILES: { html: true },
    FORBID_TAGS: ['img', 'button', 'input', 'form', 'dialog', 'audio', 'video'],
    FORBID_ATTR: ['data-evidence', 'style'],
  })
  const headings = Array.from(fragment.querySelectorAll('h2'), (heading, index) => {
    heading.id = `${id}-heading-${index}`
    heading.tabIndex = -1
    return { id: heading.id, label: heading.textContent?.trim() || '底稿章节', element: heading }
  })
  const index = headings.find(heading => heading.label === '证据索引')?.element.nextElementSibling
  const evidence = index?.matches('ul, ol') ? Array.from(index.children).flatMap(item => {
    const match = /^\[(E\d+)]\s+(.+)$/s.exec(item.textContent?.trim() ?? '')
    return match ? [{ id: match[1]!, details: match[2]! }] : []
  }) : []
  const known = new Set(evidence.map(entry => entry.id))
  const walker = document.createTreeWalker(fragment, NodeFilter.SHOW_TEXT)
  const nodes: Text[] = []
  for (let node = walker.nextNode(); node; node = walker.nextNode()) nodes.push(node as Text)
  for (const node of nodes) {
    const parent = node.parentElement
    if (!parent || index?.contains(node) || parent.closest('a, code, pre')) continue
    const references = Array.from(node.data.matchAll(/\[(E\d+)]/g)).filter(match => known.has(match[1]!))
    if (!references.length) continue
    const content = document.createDocumentFragment()
    let start = 0
    for (const match of references) {
      content.append(node.data.slice(start, match.index))
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'diligence-citation'
      button.dataset.evidence = match[1]!
      button.setAttribute('aria-label', `查看证据 ${match[1]}`)
      button.textContent = match[1]!
      content.append(button)
      start = match.index + match[0].length
    }
    content.append(node.data.slice(start))
    node.replaceWith(content)
  }
  const container = document.createElement('div')
  container.append(fragment)
  return { html: container.innerHTML, headings, evidence }
})

function goTo(headingId: string) {
  const heading = paper.value?.querySelector<HTMLElement>(`[id="${headingId}"]`)
  heading?.focus({ preventScroll: true })
  heading?.scrollIntoView({ block: 'start' })
}
function showEvidence(reference: string) {
  const entry = rendered.value.evidence.find(item => item.id === reference)
  if (!entry) return
  selectedEvidence.value = entry
  dialog.value?.showModal()
}
function onCitation(event: MouseEvent) {
  const button = event.target instanceof Element ? event.target.closest<HTMLButtonElement>('button[data-evidence]') : null
  if (button?.dataset.evidence) showEvidence(button.dataset.evidence)
}
watch(() => props.markdown, () => { dialog.value?.close(); selectedEvidence.value = undefined })
</script>

<template>
  <section class="diligence-layout diligence-report" aria-label="尽职调查初筛底稿">
    <article ref="paper" class="diligence-panel markdown-content" v-html="rendered.html" @click="onCitation"></article>
    <aside v-if="rendered.headings.length || rendered.evidence.length" class="diligence-panel diligence-index">
      <nav v-if="rendered.headings.length" aria-label="底稿导航">
        <h2>底稿导航</h2>
        <button v-for="heading in rendered.headings" :key="heading.id" type="button" class="text-button" @click="goTo(heading.id)">{{ heading.label }}</button>
      </nav>
      <div v-if="rendered.evidence.length" class="diligence-evidence-list">
        <h2>证据索引</h2>
        <button v-for="entry in rendered.evidence" :key="entry.id" type="button" class="diligence-evidence" @click="showEvidence(entry.id)">
          <strong>{{ entry.id }}</strong><span>{{ entry.details.split(' · ').slice(0, 2).join(' · ') }}</span>
        </button>
      </div>
    </aside>
    <dialog ref="dialog" class="attachment-preview diligence-evidence-dialog" :aria-labelledby="`${id}-evidence-title`">
      <header class="attachment-preview-header"><h2 :id="`${id}-evidence-title`">证据 {{ selectedEvidence?.id }}</h2>
        <button type="button" class="icon-button" aria-label="关闭证据" autofocus @click="dialog?.close()"><X :size="18" aria-hidden="true" /></button>
      </header>
      <div class="attachment-preview-content"><p>{{ selectedEvidence?.details }}</p></div>
    </dialog>
  </section>
</template>
