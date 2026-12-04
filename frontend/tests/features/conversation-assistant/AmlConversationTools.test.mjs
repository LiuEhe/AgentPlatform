// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import AmlConversationTools from '../../../src/client/features/conversation-assistant/AmlConversationTools.vue'

HTMLDialogElement.prototype.showModal ??= function () { this.open = true }
HTMLDialogElement.prototype.close ??= function () { this.open = false }

const runId = '1dfcbea8-d9d1-4d94-acfa-9a78eba7d685'
const draft = {
  role: 'assistant', run_id: runId,
  content: '# 可疑交易分析草稿\n\n**草稿运行 ID** '+runId+'\n\n**复核状态** 待人工复核',
}
const files = [
  { file_id: 'flow', original_name: '交易流水.xlsx' },
  { file_id: 'edd', original_name: '尽调表.pdf' },
  { file_id: 'extra', original_name: '开户资料.docx' },
]

test('uploads and submits a compact named review without displaying protocol fields', async () => {
  const wrapper = mount(AmlConversationTools, {
    props: { messages: [], files, draft: '', selectedIds: files.slice(0, 2).map(file => file.file_id) },
    attachTo: document.body,
  })
  expect(wrapper.find('textarea').exists()).toBe(false)
  const form = wrapper.get('form')
  expect(form.attributes('novalidate')).toBeDefined()
  await form.trigger('submit')
  expect(wrapper.get('[role="alert"]').text()).toBe('请输入可疑客户姓名。')
  expect(document.activeElement).toBe(wrapper.get('#aml-customer').element)
  await wrapper.setProps({ draft: '顾临溪' })
  await form.trigger('submit')
  expect(wrapper.emitted('submit')).toEqual([['发起反洗钱审核\n材料类别：合成\n客户名称：顾临溪']])
  wrapper.unmount()
})

test('review uses the current draft ID and a return requires an opinion', async () => {
  const wrapper = mount(AmlConversationTools, { props: { messages: [draft], files, draft: '', selectedIds: [] } })
  await wrapper.findAll('button').find(button => button.text() === '退回补查').trigger('click')
  expect(wrapper.get('#aml-review-confirm').attributes('disabled')).toBeDefined()
  expect(wrapper.get('dialog').text()).toContain('退回原因（必填）')
  await wrapper.setProps({ draft: '补查合同' })
  await wrapper.get('#aml-review-confirm').trigger('click')
  expect(wrapper.emitted('submit')).toEqual([['退回反洗钱审核\n草稿运行ID：'+runId+'\n复核意见：补查合同']])
  wrapper.unmount()
})

test('supplement can reuse earlier attachments and select the main due diligence form', async () => {
  const wrapper = mount(AmlConversationTools, {
    props: {
      messages: [{ role: 'user', file_ids: ['flow', 'edd'] },
        { role: 'assistant', content: '# 反洗钱审核退回补查' }],
      files, draft: '', selectedIds: ['extra'],
    },
  })
  await wrapper.findAll('button').find(button => button.text() === '沿用上次材料').trigger('click')
  expect(wrapper.emitted('update:selectedIds')).toEqual([[['extra', 'flow', 'edd']]])
  await wrapper.setProps({ selectedIds: ['extra', 'flow', 'edd'] })
  await wrapper.get('form').trigger('submit')
  expect(wrapper.get('[role="alert"]').text()).toBe('请从已选材料中指定主尽调表。')
  await wrapper.get('[role="group"]').findAll('button').find(button => button.text() === '尽调表.pdf').trigger('click')
  await wrapper.get('form').trigger('submit')
  expect(wrapper.emitted('submit')).toEqual([['补充反洗钱审核\n材料类别：合成\n尽调文件ID：edd']])
  wrapper.unmount()
})
