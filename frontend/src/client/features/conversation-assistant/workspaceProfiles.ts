import { MessagesSquare } from '@lucide/vue'
import type { Component } from 'vue'
import type { ConversationWorkspaceId } from './types'
import { AML_CONVERSATION_WORKSPACE } from './types'

interface WorkspaceProfile {
  name: string
  historyLabel: string
  emptyHistory: string
  newLabel: string
  accept: string
}

interface ConversationChatProfile extends WorkspaceProfile {
  workspaceId: Exclude<ConversationWorkspaceId, typeof AML_CONVERSATION_WORKSPACE>
  icon: Component
  heading: string
  welcome: string
  noSessionWelcome?: string
  composerPlaceholder?: string
  disabledPlaceholder?: string
  inputNote: string
  prompts: ReadonlyArray<{ label: string; text: string }>
}

export type ConversationWorkspaceProfile = ConversationChatProfile
  | (WorkspaceProfile & { workspaceId: typeof AML_CONVERSATION_WORKSPACE })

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
  [AML_CONVERSATION_WORKSPACE]: {
    workspaceId: AML_CONVERSATION_WORKSPACE,
    name: '反洗钱报告助手',
    historyLabel: '反洗钱审核记录',
    emptyHistory: '暂无反洗钱审核记录。',
    newLabel: '新建反洗钱审核',
    accept: '.xlsx,.pdf,.docx',
  },
}
