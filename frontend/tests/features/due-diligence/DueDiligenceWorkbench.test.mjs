// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import Workbench from '../../../src/client/features/due-diligence/DueDiligenceWorkbench.vue'
import { authKey } from '../../../src/shared/identity/useAuth'
import { ApiError } from '../../../src/shared/http/client'
import { apiRequest } from '../../../src/shared/http/client'
import { subscribeSessionRun } from '../../../src/client/api/conversations'

vi.mock('../../../src/shared/http/client', async original => ({ ...await original(), apiRequest: vi.fn() }))
vi.mock('../../../src/client/api/conversations', async original => ({ ...await original(), subscribeSessionRun: vi.fn() }))
vi.mock('../../../src/client/api/agents', () => ({ listAgents: async () => [] }))
HTMLDialogElement.prototype.showModal ??= function () { this.open = true }
HTMLDialogElement.prototype.close ??= function () { this.open = false }

const root = '/api/v1/due-diligence/cases'
const company = '合成制造有限公司'
const blank = (id, extra = {}) => ({ id, company_name: company, loan_type: '流动资金贷款', amount_wan: '50.00',
  phase: 'collecting', revision: 0, template_code: 'template2', materials: [], fields: {}, evidence: [], issues: [],
  reports: [], draft_ready: false, formal_ready: false, active_run_id: null, ...extra })
let wrapper, clean, records, handle
beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  records = []
  handle = () => { throw Error('unexpected request') }
  apiRequest.mockImplementation((url, init = {}, mode) => {
    if (!init.method && url === root) return Promise.resolve({ cases: records, next_cursor: null })
    const match = records.find(item => root + '/' + item.id === url)
    if (match && !init.method) return Promise.resolve(match)
    return handle(url, init, mode)
  })
  subscribeSessionRun.mockReturnValue(() => {})
})
afterEach(() => wrapper?.unmount())
async function show(identity = {}) {
  const auth = { phase: ref('authenticated'), user: ref({ user_id: 'u' }), epoch: ref(1), capture: () => ({ userId: 'u' }),
    isCurrent: ticket => ticket.userId === 'u', registerCleanup: fn => { clean = fn; return () => {} }, ...identity }
  wrapper = mount(Workbench, { attachTo: document.body, global: { provide: { [authKey]: auth },
    stubs: { RouterLink: true, AccountMenu: true, ThemeSwitcher: true, ModelSelector: true } } })
  await flushPromises()
}
const button = text => wrapper.findAll('button').find(el => el.text().trim() === text)
test('the numbered intake lets users choose materials before creating the case', async () => {
  const requests = []
  handle = async (url, init) => {
    requests.push(url)
    if (url === root) {
      records = [blank('new')]
      return records[0]
    }
    expect(init.body.get('file').name).toBe('合成申请书.pdf')
    return { id: 'm' }
  }
  await show()
  expect(wrapper.get('ol[aria-label="尽调进度"]').findAll('li')).toHaveLength(3)
  expect(wrapper.findAll('input[name=loan_type]')).toHaveLength(1)
  expect(wrapper.get('button[type=submit]').text()).toBe('下一步')
  expect(wrapper.text()).not.toContain('尚未选择材料')
  const input = wrapper.get('input[type=file]')
  Object.defineProperty(input.element, 'files', { value: [new File(['sample'], '合成申请书.pdf')] })
  await input.trigger('change')
  expect(wrapper.text()).toContain('合成申请书.pdf')
  expect(requests).toEqual([])
  await wrapper.get('[name=company_name]').setValue(company)
  await wrapper.get('[name=amount_wan]').setValue('50.00')
  await wrapper.get('input[name=loan_type][value="流动资金贷款"]').setValue()
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(requests).toEqual([root, root + '/new/materials'])
  expect(wrapper.get('[aria-current=step]').text()).toContain('识别与核验')
  expect(button('补充材料')).toBeTruthy()
})
test('a material name opens a dialog before recognition', async () => {
  const file = { id: 'm', file_name: '合成申请书.docx', suffix: 'docx', size_bytes: 1000, included: true, status: 'pending' }
  records = [blank('a', { materials: [file] })]
  handle = async url => {
    expect(url).toBe(root + '/a/materials/m/preview')
    return { material_id: 'm', blocks: [{ locator: '段落 1', text: '合成原件内容' }] }
  }
  await show()
  await button(file.file_name).trigger('click')
  await flushPromises()
  expect(wrapper.get('dialog[open]').text()).toContain('合成原件内容')
  expect(button('生成草稿')).toBeUndefined()
})

test('field issues with different causes open the same named review field', async () => {
  const field = '申请授信额度'
  records = [blank('a', { phase: 'review', fields: { [field]: { value: '50 万元', source: 'local', evidence_ids: ['E1'] } },
    evidence: [{ evidence_id: 'E1', field_key: field, material_id: 'm', file_name: '申请书.docx', locator: '段落 1', text: '申请金额：50 万元' }],
    issues: ['FIELD_UNVERIFIED', 'FIELD_CONFLICT'].map(code => ({ code, field_key: field, message: code, blocking: true })) })]
  await show()
  expect(wrapper.get('[aria-label="待核验字段"]').findAll('button')).toHaveLength(1)
  await wrapper.get('[aria-label="待核验字段"] button').trigger('click')
  expect(wrapper.get('[name=field_value]').element.value).toBe('50 万元')
  expect(wrapper.get('[aria-label="当前证据"]').text()).toContain('申请金额：50 万元')
  expect(wrapper.text()).not.toContain('模板 template2')
})

test('one unreadable ID offers replacement without loading the original and groups the missing evidence', async () => {
  const missing = ['BORROWER_IDENTITY', 'GOVERNANCE', 'REQUEST', 'CONTROLLER', 'CREDIT', 'LITIGATION', 'FINANCIAL']
  const fields = ['申请人名称', '统一社会信用代码', '申请授信额度', '授信用途_借款人申请',
    '期限_借款人申请', '利率_借款人申请', '借款人征信情况及不良记录', '借款人涉诉情况']
  const material = { id: 'id-card', file_name: '合成证件.jpg', type_id: 'M05', suffix: 'jpg', included: true, status: 'review', has_recognized_text: false }
  records = [blank('a', { phase: 'review', materials: [material], issues: [
    { code: 'MATERIAL_INCOMPLETE', material_id: 'id-card', message: '请检查原件。', blocking: true },
    ...missing.map(code => ({ code: 'MISSING_' + code, message: code, blocking: true })),
    ...fields.map(field_key => ({ code: 'FIELD_UNVERIFIED', field_key, message: '缺少字段证据。', blocking: true })),
  ] })]
  handle = async () => { throw Error('unexpected preview request') }
  await show()
  expect(wrapper.get('.dd-review-summary').text()).toContain('1 份材料需检查')
  expect(wrapper.get('.dd-review-summary').text()).toContain('7 类材料待补')
  expect(wrapper.get('[aria-label="待补材料"]').findAll('button')).toHaveLength(7)
  expect(wrapper.find('[aria-label="待核验字段"]').exists()).toBe(false)
  const card = wrapper.get('[aria-label="材料检查"]')
  expect(card.text()).toContain('本轮未识别到可读文字')
  expect(card.text()).toContain('下一步')
  expect(button('替换原件').classes()).toContain('button-primary')
  expect(button('重试识别')).toBeTruthy()
  expect(wrapper.find('.dd-review-detail img').exists()).toBe(false)
  expect(apiRequest.mock.calls.some(([url]) => /\/(original|preview)$/.test(url))).toBe(false)
  await wrapper.get('[data-review-group="MISSING_REQUEST"]').trigger('click')
  expect(wrapper.get('.dd-review-detail').text()).toContain('授信申请书')
  expect(wrapper.get('.dd-review-detail').text()).toContain('利率')
  expect(wrapper.get('.dd-review-detail button').text()).toContain('补充')
})
test('an ID with a recognized name but no controller evidence points to the matching material group', async () => {
  records = [blank('a', { phase: 'review', materials: [
    { id: 'card', file_name: '合成证件.jpg', type_id: 'M05', suffix: 'jpg', included: true, status: 'complete', has_recognized_text: true },
  ], evidence: [
    { evidence_id: 'name', material_id: 'card', source_field: '姓名', value: '示例姓名', locator: '图 1 OCR 行 1' },
  ], issues: [
    { code: 'SUBJECT_MISMATCH', material_id: 'card', blocking: true, message: '请核对登记主体。' },
    { code: 'MISSING_GOVERNANCE', blocking: true, message: '补充公司资料。' },
  ] })]
  await show()
  const card = wrapper.get('[aria-label="材料检查"]')
  expect(card.text()).toContain('已识别到证件姓名')
  expect(card.text()).toContain('缺少归属依据')
  expect(button('重试识别')).toBeUndefined()
  await button('补充实控人资料').trigger('click')
  expect(wrapper.get('[data-review-group="MISSING_GOVERNANCE"]').attributes('aria-pressed')).toBe('true')
  expect(wrapper.get('.dd-guide').text()).toContain('公司章程')
})
test('supplementing an application group sends the file to that case with its category', async () => {
  records = [blank('a', { phase: 'review', issues: [
    { code: 'MISSING_REQUEST', message: '需补充授信申请书。', blocking: true },
  ] })]
  const requests = []
  handle = async (url, init) => {
    requests.push([url, init.body.get('file').name, init.body.get('type_id')])
    return { id: 'm' }
  }
  await show()
  const input = wrapper.get('.dd-review-detail input[type=file]')
  const picker = vi.spyOn(input.element, 'click').mockImplementation(() => {})
  await button('补充材料').trigger('click')
  expect(picker).toHaveBeenCalledOnce()
  Object.defineProperty(input.element, 'files', { value: [new File(['sample'], '合成申请书.docx')] })
  await input.trigger('change')
  await flushPromises()
  expect(requests).toEqual([[root + '/a/materials', '合成申请书.docx', 'M31']])
})
test('invalid amount stays in the form, focuses the error and does not create a case', async () => {
  await show()
  await wrapper.get('[name=company_name]').setValue(company)
  await wrapper.get('[name=amount_wan]').setValue('1000.01')
  await wrapper.get('form').trigger('submit')
  const field = wrapper.get('[name=amount_wan]')
  expect(field.attributes('aria-invalid')).toBe('true')
  expect(document.activeElement).toBe(field.element)
  expect(apiRequest.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
})
test('uploads supported formats and only retries a failed upload', async () => {
  records = [blank('a')]
  const uploaded = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/a/materials')
    const file = init.body.get('file')
    uploaded.push(file.name)
    if (file.name === '样本.xlsx' && uploaded.length === 4) throw Error('连接中断')
    return { id: file.name }
  }
  await show()
  const input = wrapper.get('input[type=file]')
  Object.defineProperty(input.element, 'files', { configurable: true, value: ['docx','jpg','pdf','xlsx'].map(ext => new File(['x'],'样本.'+ext)) })
  await input.trigger('change')
  await flushPromises()
  expect(uploaded).toHaveLength(4)
  await button('重试上传').trigger('click')
  await flushPromises()
  expect(uploaded.slice(4)).toEqual(['样本.xlsx'])
})

test('rejects dropped DOC and XLS before upload', async () => {
  records = [blank('a')]
  const uploaded = []
  handle = async (url, init) => {
    uploaded.push(init.body.get('file').name)
    return { id: url }
  }
  await show()
  const input = wrapper.get('input[type=file]')
  Object.defineProperty(input.element, 'files', {
    configurable: true,
    value: ['doc', 'xls'].map(ext => new File(['x'], '样本.' + ext)),
  })
  await input.trigger('change')
  await flushPromises()
  expect(uploaded).toEqual([])
  expect(input.attributes('accept')).toBe('.docx,.jpg,.pdf,.xlsx')
})
test('switching cases invalidates a late stream completion and identity cleanup clears case details', async () => {
  records = [blank('a', { phase: 'processing', active_run_id: 'r' }), blank('b', { company_name: '合成乙公司' })]
  await show()
  const handlers = subscribeSessionRun.mock.calls[0][2]
  await wrapper.get('[data-case-id=b]').trigger('click')
  await flushPromises()
  handlers.onEvent({ event: 'done', run: { run_id: 'r', status: 'failed', error: { message: '迟到的失败' } } })
  await flushPromises()
  expect(wrapper.get('h1').text()).toBe('合成乙公司')
  expect(wrapper.text()).not.toContain('迟到的失败')
  clean()
  await flushPromises()
  expect(wrapper.text()).not.toContain('合成乙公司')
})

test('retry completion reads the updated case after the same login is verified', async () => {
  const phase = ref('authenticated')
  const capture = () => phase.value === 'authenticated' ? { userId: 'u' } : null
  const file = { id: 'm', file_name: '合成证件.jpg', suffix: 'jpg', size_bytes: 123, type_id: 'M05', included: true, status: 'failed' }
  records = [blank('a', { phase: 'review', materials: [file] })]
  const starts = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/a/runs')
    starts.push(JSON.parse(init.body))
    return { run_id: 'r', status: 'running', stage: '正在识别' }
  }
  const request = apiRequest.getMockImplementation()
  apiRequest.mockImplementation((url, init, mode) => {
    if (url === root + '/a' && !init?.method && !capture()) {
      return Promise.reject(new ApiError({ status: 401, message: '请先登录。' }))
    }
    return request(url, init, mode)
  })
  await show({ phase, capture })
  await button('重试识别').trigger('click')
  await flushPromises()
  expect(starts).toEqual([expect.objectContaining({ action: 'retry', material_ids: ['m'] })])
  const stop = button('停止识别')
  expect(stop.element.disabled).toBe(false)

  phase.value = 'checking'
  records = [blank('a', { phase: 'review', revision: 1, materials: [{ ...file, status: 'complete' }],
    evidence: [{ evidence_id: 'ocr1', material_id: 'm', source_field: '姓名', value: '合成姓名', locator: '图 1 OCR 行 1' }] })]
  subscribeSessionRun.mock.calls[0][2].onEvent({ event: 'done', run: { run_id: 'r', status: 'succeeded' } })
  await flushPromises()
  phase.value = 'authenticated'
  await flushPromises()

  expect(wrapper.text()).toContain('本轮已提取字段（1）')
  expect(wrapper.text()).not.toContain('请先登录。')
  expect(button('停止识别')).toBeUndefined()
  expect(starts).toHaveLength(1)
  expect(stop.classes()).toContain('button')
})

test('a stream disconnect checks the existing run after login verification', async () => {
  const phase = ref('authenticated')
  const capture = () => phase.value === 'authenticated' ? { userId: 'u' } : null
  records = [blank('a', { phase: 'processing', active_run_id: 'r' })]
  const statusPath = '/api/v1/sessions/a/runs/r'
  handle = async (url, init) => {
    expect(url).toBe(statusPath)
    expect(init.method).toBeUndefined()
    expect(phase.value).toBe('authenticated')
    return { run_id: 'r', status: 'succeeded' }
  }
  await show({ phase, capture })
  phase.value = 'checking'
  subscribeSessionRun.mock.calls[0][2].onError(Error('stream closed'))
  await flushPromises()
  expect(apiRequest.mock.calls.filter(([url]) => url === statusPath)).toHaveLength(0)
  records = [blank('a', { phase: 'review', revision: 1 })]
  phase.value = 'authenticated'
  await flushPromises()
  expect(apiRequest.mock.calls.filter(([url]) => url === statusPath)).toHaveLength(1)
  expect(button('停止识别')).toBeUndefined()
})

test('a stale review keeps the correction and its evidence for explicit resubmission', async () => {
  records = [blank('a', { phase: 'review', fields: { applicant: { value: company, source: 'extract', evidence_ids: ['E1'] } },
    evidence: [{ evidence_id: 'E1', material_id: 'm', file_name: '申请表.docx', locator: '段落 3', text: company }] })]
  handle = async () => { throw new ApiError({ status: 409, message: '案件已更新' }) }
  await show()
  await wrapper.get('[name=field_value]').setValue('修订后名称')
  await wrapper.get('[name=reason]').setValue('申请表核对')
  await button('保存核验').trigger('click')
  await flushPromises()
  expect(wrapper.get('[name=field_value]').element.value).toBe('修订后名称')
  expect(button('刷新案件')).toBeTruthy()
  expect(button('保存核验').element.disabled).toBe(true)
})

test('report generation requires explicit human confirmation; a failed download retries the same formal version', async () => {
  records = [blank('a', { phase: 'generated', draft_ready: true, formal_ready: false, revision: 7,
    reports: [{ version: 2, kind: 'formal', created_at: '2026-01-01' }] })]
  const submitted = []
  const downloaded = []
  handle = async (url, init, mode) => {
    if (init.method === 'POST') { submitted.push(JSON.parse(init.body)); return { version: 3, kind: 'draft' } }
    downloaded.push([url, mode])
    if (downloaded.length === 1) throw Error('下载中断')
    return new Blob(['docx'])
  }
  const originalCreate = URL.createObjectURL
  const originalRevoke = URL.revokeObjectURL
  URL.createObjectURL = vi.fn(() => 'blob:version-2')
  URL.revokeObjectURL = vi.fn()
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  try {
    await show()
    expect(button('生成正式报告').element.disabled).toBe(true)
    await button('生成草稿').trigger('click')
    expect(submitted).toEqual([])
    await button('确认生成').trigger('click')
    await flushPromises()
    expect(submitted).toEqual([{ kind: 'draft', reviewed: true, revision: 7, client_request_id: expect.any(String) }])
    await button('业务版 Word').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('下载中断')
    await button('业务版 Word').trigger('click')
    await flushPromises()
    expect(downloaded).toEqual(Array(2).fill([root + '/a/reports/2/business', 'blob']))
    expect(click).toHaveBeenCalledOnce()
  } finally {
    wrapper.unmount()
    wrapper = undefined
    click.mockRestore()
    URL.createObjectURL = originalCreate
    URL.revokeObjectURL = originalRevoke
  }
})
test('archive exposes preserved messages and attachments and hides writes', async () => {
  records = [blank('history', { phase: 'archived', archived_messages: [{ role: 'assistant', message_id: 'h', content: '历史初筛底稿' }],
    archived_files: [{ file_id: 'f', original_name: '合成附件.pdf' }] })]
  await show()
  expect(wrapper.text()).toContain('历史初筛底稿')
  expect(button('合成附件.pdf')).toBeTruthy()
  expect(button('上传材料')).toBeUndefined()
  expect(button('生成草稿')).toBeUndefined()
})
