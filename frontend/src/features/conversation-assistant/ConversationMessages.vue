<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import type { Component } from 'vue'
import { LoaderCircle, MessagesSquare } from '@lucide/vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import AgentCallResult from './AgentCallResult.vue'
import ConversationAttachments from './ConversationAttachments.vue'
import type { FileView, MessageView } from './types'
import { isDiligenceReport } from './dueDiligenceScope'
const props = defineProps<{
  messages: MessageView[]; files: FileView[]; busy: boolean; stage: string; streamingText: string;
  sessionId: string | null; earlier: boolean; loadingEarlier: boolean; assistantName?: string; assistantIcon?: Component; diligence?: boolean; aml?: boolean
  supplementMessageId?: string; supplementReason?: string; supplementDisabled?: boolean
}>()
const emit = defineEmits<{ 'load-earlier': []; preview: [file: FileView]; 'open-report': [id: string]; supplement: [] }>()
const viewport = ref<HTMLElement>()
let anchor: { id: string; offset: number } | null = null
function loadEarlier() {
  const el = viewport.value
  if (el) {
    const items = [...el.querySelectorAll<HTMLElement>('[data-message-id]')]
    const item = items.find(item => item.getBoundingClientRect().bottom > el.getBoundingClientRect().top)
    if (item) anchor = { id: item.dataset.messageId!, offset: item.getBoundingClientRect().top - el.getBoundingClientRect().top }
  }
  follow = false
  emit('load-earlier')
}
let follow = true
let shownReportId: string | undefined
const html = (text: string) => DOMPurify.sanitize(marked.parse(text, { async: false }))
function userText(content: string) {
  if (!props.aml) return content
  const subject = content.match(/^发起反洗钱审核\r?\n[\s\S]*?^客户名称[：:](.+)$/m)?.[1]?.trim()
  if (subject) return '审核客户 · ' + subject
  const command = content.split(/\r?\n/, 1)[0]
  if (command === '补充反洗钱审核') return '补充审核材料'
  if (command === '确认反洗钱审核' || command === '退回反洗钱审核') {
    const note = content.match(/^复核意见[：:](.+)$/m)?.[1]?.trim()
    return note ? command + '\n' + note : command
  }
  return content
}
function onScroll() {
  const el = viewport.value
  if (el) follow = el.scrollHeight - el.scrollTop - el.clientHeight < 90
}
watch(() => props.sessionId, () => { follow = true; anchor = null; shownReportId = undefined })
watch(() => [props.messages, props.busy, props.streamingText], async () => {
  await nextTick()
  if (anchor && viewport.value) {
    const item = [...viewport.value.querySelectorAll<HTMLElement>('[data-message-id]')].find(item => item.dataset.messageId === anchor!.id)
    if (item) viewport.value.scrollTop += item.getBoundingClientRect().top - viewport.value.getBoundingClientRect().top - anchor.offset
    anchor = null
    return
  }
  const el = viewport.value
  if (!el) return
  const last = props.messages.at(-1)
  if (props.aml && last?.role === 'assistant' && last.content.startsWith('# ')) {
    if (shownReportId === last.message_id) return
    shownReportId = last.message_id
    const report = el.querySelector<HTMLElement>('.message.assistant:last-of-type')
    if (report) {
      el.scrollTop += report.getBoundingClientRect().top - el.getBoundingClientRect().top
      return
    }
  }
  if (follow) el.scrollTop = el.scrollHeight
}, { immediate: true, flush: 'post' })
</script>

<template>
  <div ref="viewport" class="messages" role="log" aria-label="会话消息" aria-live="polite" @scroll="onScroll">
    <button v-if="earlier" class="text-button" type="button" :disabled="loadingEarlier" @click="loadEarlier">{{ loadingEarlier ? '正在加载…' : '加载更早消息' }}</button>
    <article v-for="message in messages" :key="message.message_id" :data-message-id="message.message_id" class="message" :class="message.role">
      <div v-if="message.role === 'assistant'" class="assistant-label"><component :is="assistantIcon ?? MessagesSquare" :size="20" aria-hidden="true" /><span>{{ assistantName ?? '会话助手' }}</span></div>
      <div class="message-main">
        <ConversationAttachments v-if="message.file_ids.length" :files="files" :selected-ids="message.file_ids" readonly @preview="emit('preview', $event)" />
        <div v-if="message.role === 'user'" class="user-text">{{ userText(message.content) }}</div>
        <button v-else-if="diligence && isDiligenceReport(message.content)" class="button" type="button" @click="emit('open-report', message.message_id)">查看尽职调查初筛底稿</button>
        <div v-else-if="message.message_id === supplementMessageId" class="diligence-followup">
          <p>{{ supplementReason }}</p>
          <button type="button" class="button button-primary" :disabled="supplementDisabled" @click="emit('supplement')">补充调查信息</button>
        </div>
        <div v-else class="markdown-content assistant-text" v-html="html(message.content)"></div>
        <AgentCallResult v-if="message.agent_call" :call="message.agent_call" />
      </div>
    </article>
    <article v-if="streamingText" class="message assistant" aria-label="正在生成的回答" aria-busy="true">
      <div class="assistant-label"><component :is="assistantIcon ?? MessagesSquare" :size="20" aria-hidden="true" /><span>{{ assistantName ?? '会话助手' }}</span></div>
      <div class="message-main"><div class="markdown-content assistant-text" v-html="html(streamingText)"></div></div>
    </article>
    <div v-if="busy" class="working" role="status"><LoaderCircle class="spin" :size="18" aria-hidden="true" />{{ stage || '正在处理…' }}</div>
  </div>
</template>
