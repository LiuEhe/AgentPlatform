// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import ConversationAttachments from '../../../src/client/features/conversation-assistant/ConversationAttachments.vue'
import { prepareSubmission } from '../../../src/client/features/conversation-assistant/conversationSubmission'

test('an uploaded PDF exposes its preview and unresolved pages', async () => {
  const file = {
    file_id: 'pdf-1', original_name: '供应商资质.pdf', size_bytes: 50, content_chars: 10, created_at: '',
    pdf: { page_count: 3, ocr_pages: [1, 2], unreadable_pages: [3] },
  }
  const wrapper = mount(ConversationAttachments, {
    props: { files: [file], selectedIds: [file.file_id], readonly: true },
  })
  try {
    expect(wrapper.text()).toContain('OCR · 2 页')
    expect(wrapper.text()).toContain('第 3 页待核验')
    await wrapper.get('button[aria-label="预览 供应商资质.pdf"]').trigger('click')
    expect(wrapper.emitted('preview')).toEqual([[file]])
    expect(wrapper.find('button[aria-label^="移除"]').exists()).toBe(false)
  } finally {
    wrapper.unmount()
  }
})

test('retry sends the original attachment IDs and model after the selection changes', () => {
  const first = prepareSubmission(null, '核查资质', ['file-1'], 'selected-model')
  const retry = prepareSubmission(first, '核查资质', ['file-1'], 'later-model')
  expect(retry).toEqual(first)
  expect(retry.model_id).toBe('selected-model')
  expect(retry.file_ids).toEqual(['file-1'])
})
