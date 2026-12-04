// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'
import { exportMarkdownToWord } from '../../../src/client/api/documents'
import AmlReviewWorkspace from '../../../src/client/features/conversation-assistant/AmlReviewWorkspace.vue'

vi.mock('../../../src/client/api/documents', () => ({ exportMarkdownToWord: vi.fn() }))

const files = [
  { file_id: 'ledger', original_name: '交易流水.xlsx' },
  { file_id: 'edd', original_name: '尽调扫描件.pdf', pdf: { ocr_pages: [1], unreadable_pages: [] } },
  { file_id: 'other', original_name: '未提交的附件.docx' },
]
const user = { role: 'user', run_id: 's', file_ids: ['ledger', 'edd'], content: '发起反洗钱审核\n客户名称：顾临溪' }
const report = '# 可疑交易分析草稿\n\n**研判结果** 存在洗钱嫌疑\n\n**调查范围** 顾临溪，账户末四位 0101，2026-01-04 至 2026-03-28\n\n## 流水核对\n\n- 笔数 58\n- 收入 137,650.00 元\n- 支出 121,537.93 元\n- 期初余额 3,200.00 元，期末余额 19,312.07 元\n\n## 材料与覆盖\n\n- 尽调扫描件.pdf · 预览表格 2 第 99 数据行（引用 edd:T2）\n- 尽调扫描件.pdf · 预览正文第 3 段（引用 edd:T3）\n\n## 待审核事项\n\n- **尚无充分解释** 多方入账后转出\n  - 营业合同尚待核对\n  - 尽调扫描件.pdf · PDF 第 1 页（引用 edd:T2）'
const draft = { role: 'assistant', run_id: 's', content: report+'\n\n**草稿运行 ID** s\n\n**复核状态** 待人工复核' }
const final = { role: 'assistant', run_id: 'final', content: '# 反洗钱审核定稿\n\n**复核状态** 已确认\n\n**原草稿运行 ID** s\n\n**人工复核意见** 已复核\n\n## 原草稿正文\n\n'+report }

let wrapper
afterEach(() => { wrapper?.unmount(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

test('no selected history renders the intake controls directly', () => {
  wrapper = mount(AmlReviewWorkspace, {
    props: { messages: [], files: [], selectedIds: [] },
    slots: { controls: '<form aria-label="材料与范围" />' },
  })
  expect(wrapper.get('form').attributes('aria-label')).toBe('材料与范围')
  expect(wrapper.text()).not.toContain('新建反洗钱审核')
})

test('the review layout shows transaction summaries and only the files cited by the current run', async () => {
  wrapper = mount(AmlReviewWorkspace, { props: { messages: [user, draft], files, selectedIds: ['other'] } })
  expect(wrapper.get('[aria-current=step]').text()).toContain('研判与复核')
  expect(wrapper.get('dl').text()).toContain('137,650.00')
  expect(wrapper.get('aside h2').text()).toBe('材料引用')
  expect(wrapper.get('aside').text()).toContain('尽调扫描件.pdf')
  expect(wrapper.get('aside').text()).not.toContain('未提交的附件')
  expect(wrapper.text()).not.toContain('预览表格 2 第 99 数据行')
  expect(wrapper.text()).not.toContain('edd:T2')
  expect(wrapper.find('[data-word-download]').exists()).toBe(false)
  await wrapper.get('aside button[aria-label="预览尽调扫描件.pdf"]').trigger('click')
  expect(wrapper.emitted('preview')).toEqual([[files[1]]])
})

test('an existing finalized report downloads and retries without re-running the review', async () => {
  const download = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:test'), revokeObjectURL: vi.fn() }))
  exportMarkdownToWord.mockRejectedValueOnce(new Error('request failed')).mockResolvedValueOnce(new Blob(['report']))
  wrapper = mount(AmlReviewWorkspace, { props: { messages: [user, draft, final], files, selectedIds: [] } })
  const button = wrapper.get('[data-word-download]')
  expect(wrapper.get('[aria-label="审核进度"]').get('[aria-current=step]').text()).toContain('报告定稿')
  await button.trigger('click')
  await flushPromises()
  expect(wrapper.get('[role=alert]').text()).toContain('可以重试')
  await button.trigger('click')
  await flushPromises()
  expect(download).toHaveBeenCalledOnce()
  const [markdown, title, signal] = exportMarkdownToWord.mock.calls.at(-1)
  expect(title).toBe('反洗钱审核定稿')
  expect(signal).toBeInstanceOf(AbortSignal)
  expect(markdown).not.toContain('预览表格 2 第 99 数据行')
  expect(markdown).toContain('- 交易流水.xlsx')
  expect(markdown).toContain('- 尽调扫描件.pdf')
  expect(markdown).toContain('营业合同尚待核对')
})
