import { FileSearch, MessagesSquare } from '@lucide/vue'
import type { Component } from 'vue'
import type { ConversationWorkspaceId } from './types'

export interface ConversationWorkspaceProfile {
  workspaceId: ConversationWorkspaceId
  name: string
  icon: Component
  historyLabel: string
  emptyHistory: string
  newLabel: string
  heading: string
  welcome: string
  noSessionWelcome?: string
  accept: string
  composerPlaceholder?: string
  disabledPlaceholder?: string
  inputNote: string
  prompts: ReadonlyArray<{ label: string; text: string }>
}

export const workspaceProfiles: Record<ConversationWorkspaceId, ConversationWorkspaceProfile> = {
  conversation_assistant: {
    workspaceId: 'conversation_assistant',
    name: '会话助手',
    icon: MessagesSquare,
    historyLabel: '会话记录',
    emptyHistory: '暂无会话，点击新建对话开始。',
    newLabel: '新建对话',
    heading: '有什么想一起聊聊的？',
    welcome: '提问、写作，或整理一段材料。你可以从任何问题开始。',
    noSessionWelcome: '暂无会话，点击新建对话开始。',
    accept: '.docx,.pdf,.xlsx,.pptx',
    inputNote: '文件随消息展示 · 会话历史已保存',
    prompts: ['你好，介绍一下你自己', '帮我写一封会议邀请', '聊聊怎么整理工作思路'].map(text => ({ label: text, text })),
  },
  due_diligence: {
    workspaceId: 'due_diligence',
    name: '尽职调查助手',
    icon: FileSearch,
    historyLabel: '尽调会话记录',
    emptyHistory: '暂无尽调会话。',
    newLabel: '新建尽调会话',
    heading: '发起一项尽职调查。',
    welcome: '上传公开披露或合成资料（PDF、XLSX），并填写调查范围。',
    accept: '.pdf,.xlsx',
    composerPlaceholder: '回复待核实事项时，请以「补充尽调」开头。',
    disabledPlaceholder: '先新建尽调会话，再上传材料并填写调查范围。',
    inputNote: '文件随消息展示 · 底稿归档在尽调会话',
    prompts: [],
  },
}
