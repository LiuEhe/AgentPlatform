// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { afterEach, expect, test } from 'vitest'
import DueDiligenceForm from '../../../src/client/features/conversation-assistant/DueDiligenceForm.vue'
import DueDiligenceReport from '../../../src/client/features/conversation-assistant/DueDiligenceReport.vue'
import { diligenceFollowup, readDiligenceRequest } from '../../../src/client/features/conversation-assistant/dueDiligenceScope'

const wrappers = []
function render(component, props) {
  const wrapper = mount(component, { props, attachTo: document.body })
  wrappers.push(wrapper)
  return wrapper
}
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

test('an invalid investigation focuses the first field and associates its inline error', async () => {
  const wrapper = render(DueDiligenceForm, { scope: null, files: [], selectedIds: [], disabled: false, canStop: false })
  const form = wrapper.get('form')
  expect(form.attributes('novalidate')).toBeDefined()
  await form.trigger('submit')
  const entity = wrapper.get('input[name="entity"]')
  expect(document.activeElement).toBe(entity.element)
  expect(entity.attributes('aria-invalid')).toBe('true')
  expect(wrapper.get(`#${entity.attributes('aria-describedby')}`).text()).toContain('请输入企业法定名称')
  expect(wrapper.emitted('submit')).toBeUndefined()
})

test('valid dates and the public material declaration are submitted using the existing conversation grammar', async () => {
  const wrapper = render(DueDiligenceForm, {
    scope: { entity: '示例科技有限公司', jurisdiction: '中国大陆', asOf: '2025-02-29', purpose: '资料初筛', timezone: 'UTC', category: '公开' },
    files: [], selectedIds: ['pdf', 'xlsx'], disabled: false, canStop: false,
  })
  await wrapper.get('form').trigger('submit')
  expect(wrapper.emitted('submit')).toBeUndefined()
  await wrapper.setProps({ scope: { ...wrapper.props('scope'), asOf: '2024-02-29' } })
  await wrapper.get('form').trigger('submit')
  expect(wrapper.emitted('submit')).toEqual([[
    '发起尽调。\n企业法定名称：示例科技有限公司\n注册辖区：中国大陆\n调查截止日：2024-02-29\n时区：UTC\n调查目的：资料初筛\n材料类别：公开',
  ]])
})

test('a material date can be sent in a supplement without re-entering the investigation scope', async () => {
  const files = [
    { file_id: 'pdf', original_name: '年报.pdf' },
    { file_id: 'xlsx', original_name: '年结.xlsx' },
  ]
  const availableDates = { pdf: '2026-02-29', xlsx: '2026-04-30' }
  const scope = { entity: '', jurisdiction: '', asOf: '', purpose: '', timezone: '', category: '', availableDates }
  const wrapper = render(DueDiligenceForm, {
    scope, files, selectedIds: ['pdf'], disabled: false, canStop: false, supplement: true,
  })
  await wrapper.get('form').trigger('submit')
  const input = wrapper.get('input[aria-label="年报.pdf 可用日期（可选）"]')
  expect(document.activeElement).toBe(input.element)
  expect(input.attributes('aria-invalid')).toBe('true')
  expect(wrapper.emitted('submit')).toBeUndefined()

  await wrapper.setProps({ scope: { ...scope, availableDates: { ...availableDates, pdf: '2026-02-28' } } })
  await wrapper.get('form').trigger('submit')
  expect(wrapper.emitted('submit')).toEqual([['补充尽调。\n材料可用日期：年报.pdf：2026-02-28']])
})

test('pending clarification is distinct from the start guide and previous inputs can be recovered from history', () => {
  expect(diligenceFollowup('当前可用原件无法核实调查主体。请用「补充尽调」确认法定名称、标识或提供对应原件及可用日期。')).toContain('可用日期')
  expect(diligenceFollowup('请用「发起尽调」开始调查，或用「补充尽调」继续提供待确认信息。')).toBe('')

  const files = [{ file_id: 'pdf', original_name: '年报.pdf' }]
  const initial = readDiligenceRequest('发起尽调。\n企业法定名称：示例有限公司\n材料类别：合成', files)
  const supplement = readDiligenceRequest('补充尽调。\n材料可用日期：年报.pdf：2026-02-28', files, initial.scope)
  expect(supplement.scope).toMatchObject({
    entity: '示例有限公司', category: '合成', availableDates: { pdf: '2026-02-28' },
  })
})

test('the report links findings to its own evidence and sanitizes the Markdown', () => {
  const markdown = '# 尽职调查初筛底稿\n\n## 核查发现\n\n- [E1] 已核实。\n\n## 证据索引\n\n- [E1] 年报.pdf · 第 5 页 · 附件 file-1 · 收入摘要\n\n<script>bad()</script>'
  const wrapper = render(DueDiligenceReport, { markdown })
  expect(wrapper.get('nav').text()).toContain('核查发现')
  expect(wrapper.get('article button[data-evidence="E1"]').text()).toBe('E1')
  expect(wrapper.get('aside').text()).toContain('年报.pdf')
  expect(wrapper.find('script').exists()).toBe(false)
})
