// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import ConversationMessages from '../../../src/client/features/conversation-assistant/ConversationMessages.vue'

test('the due diligence report and its evidence render in the assistant message', () => {
  const wrapper = mount(ConversationMessages, {
    props: {
      sessionId: 'due-session',
      assistantName: '尽职调查助手',
      messages: [{
        message_id: 'message-1', role: 'assistant', sequence: 2,
        content: '# 尽职调查初筛底稿\n\n## 证据索引\n\n- [E1] 年报，第 5 页',
        file_ids: [], agent_call: null,
      }],
      files: [], busy: false, stage: '', streamingText: '',
      earlier: false, loadingEarlier: false,
    },
  })
  try {
    expect(wrapper.get('.assistant-label').text()).toBe('尽职调查助手')
    expect(wrapper.get('.assistant-text h1').text()).toBe('尽职调查初筛底稿')
    expect(wrapper.get('.assistant-text li').text()).toBe('[E1] 年报，第 5 页')
    expect(wrapper.find('.agent-result').exists()).toBe(false)
  } finally {
    wrapper.unmount()
  }
})
