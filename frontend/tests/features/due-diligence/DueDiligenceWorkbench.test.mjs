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
  phase: 'collecting', revision: 0, template_code: 'template1', materials: [], fields: {}, evidence: [], issues: [],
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
    if (match && !init.method) return Promise.resolve({
      ...match, evidence: match.evidence.map(item => ({ reviewable: true, ...item })),
    })
    return handle(url, init, mode)
  })
  subscribeSessionRun.mockReturnValue(() => {})
})
afterEach(() => wrapper?.unmount())
async function show(identity = {}, stubModel = true) {
  const auth = { phase: ref('authenticated'), user: ref({ user_id: 'u' }), epoch: ref(1), capture: () => ({ userId: 'u' }),
    isCurrent: ticket => ticket.userId === 'u', registerCleanup: fn => { clean = fn; return () => {} }, ...identity }
  wrapper = mount(Workbench, { attachTo: document.body, global: { provide: { [authKey]: auth },
    stubs: { RouterLink: true, AccountMenu: true, ThemeSwitcher: true, ModelSelector: stubModel } } })
  await flushPromises()
}
const button = text => wrapper.findAll('button').find(el => el.text().trim() === text)

test('the category picker shows disabled entries and exposes named mock credit separately', async () => {
  records = [blank('a', {
    material_types: { M31: '授信申请与审批材料', M67: '用电信息', M05: '身份证' },
    selectable_material_types: ['M05', 'M67'],
    materials: [{ id: 'm', file_name: '合成材料.pdf', suffix: 'pdf', size_bytes: 1000,
      included: true, status: 'pending', type_id: null }],
    credit_lookup: { source: 'mock', subject_name: company, report_date: '2026-12-01',
      ownership: { actual_controller: '示例控制人甲', shareholders: [{ name: '示例控制人甲', share_percent: '70.00' }] },
      accounts: [{ institution: '示例银行', kind: '流动资金贷款', status: '正常',
        balance_yuan: '10000.00', overdue_yuan: '0.00' }] },
  })]
  await show()
  await button('未分类').trigger('click')
  const dialog = wrapper.get('dialog[open]')
  const choices = dialog.findAll('.dd-category-options button')
  expect(choices.map(choice => [choice.text(), choice.element.disabled])).toEqual([
    ['身份证', false], ['用电信息', false], ['授信申请与审批材料', true],
  ])
  await dialog.get('input').setValue('M31')
  expect(dialog.get('.dd-category-options button').element.disabled).toBe(true)
  await dialog.get('[aria-label="关闭弹窗"]').trigger('click')
  await button('查看模拟详情').trigger('click')
  const demo = wrapper.get('[aria-label="模拟征信"]')
  expect(demo.text()).toContain(company)
  expect(demo.text()).toContain('示例银行')
  expect(demo.text()).toContain('模拟数据')
})

test('switching missing review items focuses their details without scrolling the page', async () => {
  records = [blank('a', { phase: 'review', issues: [
    { code: 'MISSING_BORROWER_IDENTITY', message: '补充执照。', blocking: true },
    { code: 'MISSING_FINANCIAL', message: '补充报表。', blocking: true },
  ] })]
  await show()
  const viewport = wrapper.get('.dd-content').element
  viewport.scrollTop = 600
  const detail = wrapper.get('.dd-review-detail')
  detail.element.scrollTop = 240
  const focus = vi.spyOn(detail.element, 'focus')
  await wrapper.get('[data-review-group="MISSING_FINANCIAL"]').trigger('click')
  expect(focus).toHaveBeenCalledWith({ preventScroll: true })
  expect(viewport.scrollTop).toBe(600)
  expect(detail.element.scrollTop).toBe(0)
  expect(detail.text()).toContain('财务或经营材料')
})

test('mock credit contains ownership and the real governance material actions', async () => {
  records = [blank('a', { phase: 'review', issues: [
    { code: 'MISSING_GOVERNANCE', message: '补充章程。', blocking: true },
    { code: 'MISSING_FINANCIAL', message: '补充报表。', blocking: true },
  ], materials: [{ id: 'charter', file_name: '合成章程.pdf', type_id: 'M04', included: true, status: 'review' }],
  credit_lookup: { source: 'mock', subject_name: company, report_date: '2026-12-01', accounts: [],
    ownership: { actual_controller: '示例控制人甲', shareholders: [{ name: '示例控制人甲', share_percent: '70.00' }] },
  } })]
  await show()
  expect(wrapper.find('[data-review-group="MISSING_GOVERNANCE"]').exists()).toBe(false)
  expect(wrapper.get('[data-review-group="MISSING_FINANCIAL"]').exists()).toBe(true)
  await button('查看模拟详情').trigger('click')
  const demo = wrapper.get('[aria-label="模拟征信"]')
  expect(demo.text()).toContain('股权与实际控制人')
  expect(demo.text()).toContain('70.00%')
  expect(demo.text()).toContain('合成章程.pdf')
  expect(demo.text()).toContain('补充材料')
})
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
  expect(wrapper.get('ol[aria-label="尽调进度"]').findAll('li')).toHaveLength(4)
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
  expect(wrapper.get('[aria-current=step]').text()).toContain('建档与材料')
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
  expect(button('生成 Word 报告')).toBeUndefined()
})

test('removing materials immediately hides them without a separate excluded list', async () => {
  const files = Array.from({ length: 10 }, (_, index) => ({ id: `m${index}`, file_name: `合成材料 ${index}.pdf`,
    suffix: 'pdf', size_bytes: 2000, included: true, status: 'pending' }))
  records = [blank('a', { materials: files })]
  handle = async (url, init) => {
    expect(init.method).toBe('PATCH')
    expect(JSON.parse(init.body)).toEqual(expect.objectContaining({ included: false }))
    const c = records[0]
    records = [{ ...c, revision: c.revision + 1, materials: c.materials.map(file =>
      url.endsWith('/' + file.id) ? { ...file, included: false } : file) }]
  }
  await show()
  for (const file of files.slice(0, 2)) {
    await wrapper.get(`[aria-label="移除 ${file.file_name}"]`).trigger('click')
    await flushPromises()
  }
  const list = wrapper.get('[aria-label="材料清单"]')
  expect(list.text()).toContain('8 份参与识别')
  expect(list.text()).not.toContain('10 / 64 件')
  expect(list.text()).not.toContain('已移出')
  for (const file of files.slice(0, 2)) expect(list.text()).not.toContain(file.file_name)
  expect(list.find('[aria-label^="重新纳入"]').exists()).toBe(false)
  expect(list.findAll('[data-material-id]')).toHaveLength(8)
})

test('field issues open one draft field, and conflicting candidates require a correction', async () => {
  const field = '申请授信额度'
  records = [blank('a', { phase: 'review', fields: { [field]: { value: '50 万元', source: 'local', evidence_ids: ['E1'] } },
    evidence: [
      { evidence_id: 'E1', field_key: field, material_id: 'm', file_name: '申请书.docx', locator: '段落 1', text: '申请金额：50 万元', value: '50 万元' },
      { evidence_id: 'E2', field_key: field, material_id: 'n', file_name: '补充申请书.docx', locator: '段落 2', text: '申请金额：60 万元', value: '60 万元' },
    ],
    issues: ['FIELD_UNVERIFIED', 'FIELD_CONFLICT'].map(code => ({ code, field_key: field, message: code, blocking: true })) })]
  const submitted = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/a/review')
    submitted.push(JSON.parse(init.body))
    records = [{ ...records[0], revision: 1, fields: { [field]: { value: '60 万元', source: 'manual', confirmed: true, evidence_ids: ['E2'] } }, issues: [] }]
    return records[0]
  }
  await show()
  expect(wrapper.get('[aria-current=step]').text()).toContain('调查复核')
  expect(wrapper.get('[aria-label="待核对字段"]').findAll('button')).toHaveLength(1)
  expect(wrapper.get('[aria-label="草稿值"]').text()).toContain('50 万元')
  expect(wrapper.get('[aria-label="当前证据"]').text()).toContain('申请金额：50 万元')
  expect(button('确认字段')).toBeUndefined()
  await button('更正字段').trigger('click')
  expect(wrapper.find('[name=reason]').exists()).toBe(false)
  await wrapper.get('[aria-label="查看证据：补充申请书.docx · 段落 2"]').trigger('click')
  await button('采用此证据').trigger('click')
  expect(wrapper.get('[name=field_value]').element.value).toBe('60 万元')
  expect(submitted).toEqual([])
  await button('保存全部').trigger('click')
  await flushPromises()
  expect(submitted).toEqual([{ revision: 0, fields: [{ field_key: field, value: '60 万元', evidence_ids: ['E2'] }] }])
  expect(wrapper.get('[aria-label="已确认字段"]').text()).toContain('申请金额')
  expect(wrapper.text()).not.toContain('模板 template1')
})

test('save all confirms supported candidates together and skips an unsupported value', async () => {
  const field = '申请授信额度'
  records = [blank('a', { phase: 'review', revision: 2, fields: {
    '申请人名称': { value: company, source: 'manual', confirmed: true, evidence_ids: [] },
    [field]: { value: '50 万元', source: 'model', confirmed: false, evidence_ids: ['E1'] },
    '期限_借款人申请': { value: '12个月', source: 'model', confirmed: false, evidence_ids: ['E3'] },
    '授信用途_借款人申请': { value: '周转', source: 'local', confirmed: false, evidence_ids: ['E2'] },
  }, evidence: [
    { evidence_id: 'E1', field_key: field, material_id: 'm', file_name: '申请书.docx', locator: '段落 1', text: '申请金额：50 万元', value: '50 万元' },
    { evidence_id: 'E2', field_key: '授信用途_借款人申请', material_id: 'm', file_name: '申请书.docx', locator: '段落 2', text: '贷款用途：采购', value: '采购' },
    { evidence_id: 'E3', field_key: '期限_借款人申请', material_id: 'm', file_name: '申请书.docx', locator: '段落 3', text: '期限：12个月', value: '12个月' },
  ] })]
  const submitted = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/a/review')
    submitted.push(JSON.parse(init.body))
    records = [{ ...records[0], revision: 3, fields: Object.fromEntries(
      Object.entries(records[0].fields).map(([key, candidate]) => [key, { ...candidate, confirmed: ['申请人名称', field, '期限_借款人申请'].includes(key) }]),
    ) }]
    return records[0]
  }
  await show()
  expect(wrapper.get('[aria-label="草稿值"]').text()).toContain('50 万元')
  expect(wrapper.get('[aria-label="草稿值"]').text()).toContain('模型候选')
  expect(button('确认字段')).toBeUndefined()
  await button('保存全部').trigger('click')
  await flushPromises()
  expect(submitted).toEqual([{ revision: 2, fields: [
    { field_key: field, value: '50 万元', evidence_ids: ['E1'] },
    { field_key: '期限_借款人申请', value: '12个月', evidence_ids: ['E3'] },
  ] }])
  expect(wrapper.get('[aria-label="已确认字段"]').text()).toContain('申请金额')
  await wrapper.get('[aria-label="待核对字段"] button').trigger('click')
  expect(wrapper.get('[aria-label="草稿值"]').text()).toContain('周转')
  expect(button('确认字段')).toBeUndefined()
})

test('unreadable files stay in the materials list while draft evidence gaps remain grouped', async () => {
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
  expect(wrapper.get('.dd-review-summary').text()).toContain('7 项内容待补')
  expect(wrapper.get('[aria-label="待补内容"]').findAll('button')).toHaveLength(7)
  expect(wrapper.find('[aria-label="待核对字段"]').exists()).toBe(false)
  expect(wrapper.get('[aria-label="草稿审阅清单"]').text()).not.toContain(material.file_name)
  expect(wrapper.get('[aria-label="草稿审阅清单"]').text()).not.toContain('需检查')
  expect(apiRequest.mock.calls.some(([url]) => /\/(original|preview)$/.test(url))).toBe(false)
  await wrapper.get('[data-review-group="MISSING_REQUEST"]').trigger('click')
  expect(wrapper.get('.dd-review-detail').text()).toContain('授信申请书')
  expect(wrapper.get('.dd-review-detail').text()).toContain('利率')
  expect(wrapper.get('.dd-review-detail button').text()).toContain('补充')
  await button('返回材料').trigger('click')
  expect(wrapper.get('[aria-label="材料清单"]').text()).toContain('本轮未识别到可读文字')
  expect(wrapper.get('[aria-label="替换 合成证件.jpg"]').exists()).toBe(true)
  expect(button('重试识别')).toBeTruthy()
})
test('an ID with a recognized name but no controller evidence points to the matching material group', async () => {
  records = [blank('a', { phase: 'review', materials: [
    { id: 'card', file_name: '合成证件.jpg', type_id: 'M05', suffix: 'jpg', included: true, status: 'complete', has_recognized_text: true },
  ], evidence: [
    { evidence_id: 'name', material_id: 'card', source_field: '姓名', value: '示例姓名', locator: '图 1 OCR 行 1' },
  ], issues: [
    { code: 'SUBJECT_UNVERIFIED', material_id: 'card', blocking: true, message: '缺少归属依据。' },
    { code: 'MISSING_GOVERNANCE', blocking: true, message: '补充公司资料。' },
  ] })]
  await show()
  expect(wrapper.get('[aria-label="草稿审阅清单"]').text()).not.toContain('合成证件.jpg')
  expect(wrapper.get('[data-review-group="MISSING_GOVERNANCE"]').attributes('aria-pressed')).toBe('true')
  expect(wrapper.get('.dd-guide').text()).toContain('公司章程')
})
test.each([['MISSING_REQUEST', null], ['MISSING_CONTROLLER', 'M05']])(
  'supplementing %s only preselects an enabled category', async (code, expected) => {
  records = [blank('a', { phase: 'review', selectable_material_types: ['M05'], issues: [
    { code, message: '需补充材料。', blocking: true },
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
  expect(requests).toEqual([[root + '/a/materials', '合成申请书.docx', expected]])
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

test('sidebar deletes the selected row without opening it or changing the active case', async () => {
  records = [blank('a'), blank('b', { company_name: '合成乙公司' })]
  const removed = []
  handle = async (url, init) => {
    expect(init.method).toBe('DELETE')
    removed.push(url)
  }
  await show()
  await wrapper.get('.dd-sidebar [aria-label="删除案件：合成乙公司"]').trigger('click')
  expect(wrapper.get('dialog[open]').text()).toContain('合成乙公司')
  expect(removed).toEqual([])
  await button('永久删除').trigger('click')
  await flushPromises()
  expect(removed).toEqual(['/api/v1/sessions/b?agent_id=due_diligence'])
  expect(wrapper.get('h1').text()).toBe(company)
  expect(wrapper.find('[data-case-id=b]').exists()).toBe(false)
})

test('recognition shows intermediate progress before switching back to review', async () => {
  records = [blank('a', { phase: 'processing', active_run_id: 'r' })]
  await show()
  const handlers = subscribeSessionRun.mock.calls[0][2]
  handlers.onEvent({ event: 'state', run: { run_id: 'r', status: 'running', stage: '已处理 3/8 份材料' } })
  await flushPromises()
  expect(wrapper.get('[role=progressbar]').attributes('aria-valuenow')).toBe('3')
  expect(wrapper.get('[role=progressbar]').attributes('aria-valuemax')).toBe('8')
  expect(wrapper.get('.dd-run-notice').text()).toContain('已处理 3/8 份材料')
  expect(wrapper.find('.dd-content [role=progressbar]').exists()).toBe(false)
  records = [blank('a', { phase: 'review', revision: 1 })]
  handlers.onEvent({ event: 'done', run: { run_id: 'r', status: 'succeeded' } })
  await flushPromises()
  expect(wrapper.find('[role=progressbar]').exists()).toBe(false)
  expect(wrapper.find('.dd-review-summary').isVisible()).toBe(true)
})

test('a silent event connection still shows progress and completion from the existing run', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  try {
    records = [blank('a', { phase: 'processing', active_run_id: 'r' })]
    const statusPath = '/api/v1/sessions/a/runs/r'
    let status = { run_id: 'r', status: 'running', stage: '已处理 1/4 份材料' }
    handle = async (url, init) => {
      expect(url).toBe(statusPath)
      expect(init.method).toBeUndefined()
      return status
    }
    await show()
    const handlers = subscribeSessionRun.mock.calls[0][2]
    handlers.onEvent({ event: 'snapshot', run: { run_id: 'r', status: 'queued', stage: '等待处理' } })
    await flushPromises()
    expect(wrapper.get('.dd-run-notice').text()).toContain('已提交，等待开始识别')
    expect(wrapper.get('[role=progressbar]').attributes('aria-valuenow')).toBeUndefined()

    await vi.advanceTimersByTimeAsync(3000)
    expect(wrapper.get('[role=progressbar]').attributes('aria-valuenow')).toBe('1')
    expect(wrapper.get('[role=progressbar]').attributes('aria-valuemax')).toBe('4')
    records = [blank('a', { phase: 'review', revision: 1 })]
    status = { run_id: 'r', status: 'succeeded', stage: '已完成' }
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(wrapper.get('.dd-review-summary').isVisible()).toBe(true)
    expect(wrapper.find('[role=progressbar]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(6000)
    expect(apiRequest.mock.calls.filter(([url]) => url === statusPath)).toHaveLength(2)
  } finally { vi.useRealTimers() }
})

test('an uploaded license with uncertain classification offers correction and leaves valid drafts available', async () => {
  records = [blank('a', { phase: 'review', draft_ready: true, material_types: { M03: '营业执照' }, materials: [
    { id: 'license', file_name: '营业执照.jpg', type_id: 'M99', suffix: 'jpg', included: true, status: 'review' },
  ], issues: [{ code: 'MISSING_BORROWER_IDENTITY', blocking: true, message: '请补充或核对借款主体。' }] })]
  await show()
  const row = wrapper.get('[data-review-group="MISSING_BORROWER_IDENTITY"]')
  expect(row.text()).toContain('待补证据')
  await row.trigger('click')
  expect(wrapper.get('.dd-review-detail').text()).toContain('营业执照.jpg')
  await wrapper.get('[aria-label="确认营业执照.jpg的分类"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('dialog[open]').text()).toContain('选择材料分类')
  await wrapper.get('dialog[open] [aria-label="关闭弹窗"]').trigger('click')
  await button('返回草稿审阅').trigger('click')
  await button('进入报告确认').trigger('click')
  expect(button('生成 Word 报告').element.disabled).toBe(false)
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
  await button('返回材料').trigger('click')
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

  expect(wrapper.get('.dd-review-summary').isVisible()).toBe(true)
  await button('返回材料').trigger('click')
  expect(wrapper.get('[aria-label="材料清单"]').text()).toContain('本轮已提取字段（1）')
  expect(wrapper.text()).not.toContain('请先登录。')
  expect(button('停止识别')).toBeUndefined()
  expect(starts).toHaveLength(1)
  expect(stop.classes()).toContain('button')
})

test('a previously read charter can be recognized again on its own', async () => {
  const files = ['complete', 'review'].map(status => ({ id: status, file_name: `合成章程-${status}.docx`,
    suffix: 'docx', size_bytes: 123, type_id: 'M04', included: true, status }))
  records = [blank('a', { phase: 'review', revision: 2, materials: files })]
  const requests = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/a/runs')
    requests.push(JSON.parse(init.body))
    return { run_id: 'r', status: 'running', stage: '正在识别' }
  }
  await show()
  await button('返回材料').trigger('click')
  const materials = wrapper.get('[aria-label="材料清单"]')
  expect(materials.text()).not.toContain('待复核')
  expect(materials.get('[aria-label="重试识别 合成章程-review.docx"]').exists()).toBe(true)
  await materials.get('[aria-label="重试识别 合成章程-complete.docx"]').trigger('click')
  await flushPromises()
  expect(requests).toEqual([expect.objectContaining({ action: 'retry', revision: 2, material_ids: ['complete'] })])
})

test('batch retry sends only failed, partially read, or unmapped materials in one run', async () => {
  const file = (id, status, included = true) => ({ id, file_name: `${id}.pdf`, status, included,
    suffix: 'pdf', size_bytes: 123, type_id: 'M04' })
  records = [blank('a', { phase: 'review', revision: 6, materials: [
    file('failed', 'failed'), file('missing', 'review'), file('partial', 'review'),
    file('already-extracted', 'review'), file('finished', 'complete'), file('new', 'pending'),
    file('excluded', 'failed', false),
  ], issues: [{ code: 'PARTIAL_MATERIAL', material_id: 'partial', blocking: true }], evidence: [
    { evidence_id: 'e1', material_id: 'already-extracted', field_key: '实际控制人' },
    { evidence_id: 'e2', material_id: 'partial', field_key: '申请人名称' },
  ] })]
  const requests = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/a/runs')
    requests.push(JSON.parse(init.body))
    return { run_id: 'r', status: 'running', stage: '已处理 0/3 份材料' }
  }
  await show()
  await button('返回材料').trigger('click')
  const retry = button('批量重试识别（3 份）')
  expect(retry).toBeDefined()
  await retry.trigger('click')
  await flushPromises()
  expect(requests).toEqual([expect.objectContaining({
    action: 'retry', revision: 6, material_ids: ['failed', 'missing', 'partial'],
  })])
  expect(button('批量重试识别（3 份）').element.disabled).toBe(true)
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
    evidence: [{ evidence_id: 'E1', field_key: 'applicant', material_id: 'm', file_name: '申请表.docx', locator: '段落 3', text: '修订后名称', value: '修订后名称' }] })]
  handle = async () => { throw new ApiError({ status: 409, message: '案件已更新' }) }
  await show()
  await button('更正字段').trigger('click')
  await wrapper.get('[name=field_value]').setValue('修订后名称')
  await button('保存全部').trigger('click')
  await flushPromises()
  expect(wrapper.get('[name=field_value]').element.value).toBe('修订后名称')
  expect(button('刷新案件')).toBeTruthy()
  expect(button('保存全部').element.disabled).toBe(true)
  records = [{ ...records[0], revision: 1, evidence: [{ evidence_id: 'E2', field_key: 'applicant', material_id: 'm', file_name: '申请表.docx', locator: '段落 4', text: '修订后名称', value: '修订后名称' }] }]
  await button('刷新案件').trigger('click')
  await flushPromises()
  expect(wrapper.get('[name=field_value]').element.value).toBe('修订后名称')
  expect(wrapper.text()).toContain('原选证据已变化')
  const submitted = []
  handle = async (url, init) => { submitted.push(JSON.parse(init.body)); return records[0] }
  await button('采用此证据').trigger('click')
  await button('保存全部').trigger('click')
  await flushPromises()
  expect(submitted).toEqual([{ revision: 1, fields: [{ field_key: 'applicant', value: '修订后名称', evidence_ids: ['E2'] }] }])
})

test('report confirmation renders current Markdown findings even before Word is available', async () => {
  records = [blank('a', { phase: 'review', company_name: '合成 [**公司**](https://example.test)',
    fields: {
      '经营范围': { value: '制造业', confirmed: true, source: 'manual', evidence_ids: ['e'] },
      '期限_借款人申请': { value: '24个月', confirmed: false, source: 'evidence', evidence_ids: ['f'] },
    }, issues: [{ code: 'MISSING_CREDIT', message: '待补充企业征信报告。', blocking: true }] })]
  await show()
  await button('进入报告确认').trigger('click')
  const preview = wrapper.get('[aria-label="报告正文预览"]')
  expect(preview.find('h3').exists()).toBe(true)
  expect(preview.text()).toContain('合成 [**公司**](https://example.test)')
  expect(preview.text()).toContain('制造业')
  expect(preview.text()).not.toContain('待补充企业征信报告。')
  expect(wrapper.get('[aria-label="正式报告待处理事项"]').text()).toContain('待补充企业征信报告。')
  expect(preview.text()).not.toContain('24个月')
  expect(preview.find('a').exists()).toBe(false)
  expect(button('生成 Word 报告').element.disabled).toBe(true)
  expect(apiRequest.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
})

test('report preview shows a confirmed field and the remaining material requirement', async () => {
  const key = '借款人征信情况及不良记录'
  records = [blank('a', { phase: 'review', draft_ready: true,
    fields: { [key]: { value: '无逾期记录', confirmed: true, source: 'manual', evidence_ids: ['e'] } },
    issues: [{ code: 'FIELD_EVIDENCE_INCOMPLETE', field_key: key, blocking: true,
      message: '借款人征信情况及不良记录已核对，正式报告仍需补齐该字段的引用材料。' }] })]
  await show()
  await button('进入报告确认').trigger('click')
  const report = wrapper.get('[aria-label="报告预览"]')
  expect(report.text()).toContain('无逾期记录')
  expect(report.text()).toContain('正式报告仍需补齐该字段的引用材料')
  expect(report.findAll('h3').map(heading => heading.text())).toContain('正式报告待处理事项')
  expect(report.text()).not.toContain('未核验字段')
})

test('edits in multiple blank fields persist with one save and appear in a partial report', async () => {
  const keys = ['授信用途_借款人申请', '期限_借款人申请', '利率_借款人申请']
  records = [blank('a', { draft_ready: true, manual_field_keys: keys })]
  const submitted = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/a/review')
    const payload = JSON.parse(init.body)
    submitted.push(payload)
    records = [{ ...records[0], revision: 1, fields: Object.fromEntries(
      payload.fields.map(edit => [edit.field_key, { ...edit, source: 'manual', confirmed: true }]),
    ) }]
    return records[0]
  }
  await show()
  await button('填写草稿').trigger('click')
  await button('授信用途').trigger('click')
  await wrapper.get('[name=field_value]').setValue('采购包装材料')
  await button('期限').trigger('click')
  await wrapper.get('[name=field_value]').setValue('12个月')
  expect(submitted).toEqual([])
  await button('保存全部').trigger('click')
  await flushPromises()
  expect(submitted).toEqual([{ revision: 0, fields: [
    { field_key: keys[0], value: '采购包装材料', evidence_ids: [] },
    { field_key: keys[1], value: '12个月', evidence_ids: [] },
  ] }])
  await button('进入报告确认').trigger('click')
  const body = wrapper.get('[aria-label="报告正文预览"]').text()
  for (const value of ['采购包装材料', '12个月', '手工填写']) expect(body).toContain(value)
  expect(body).not.toContain('利率')
  expect(button('生成 Word 报告').element.disabled).toBe(false)
})

test('Word exports a selected draft immediately and retries the same version after a download failure', async () => {
  records = [blank('a', { phase: 'generated', draft_ready: true, formal_ready: true, revision: 7,
    reports: [{ version: 2, kind: 'formal', created_at: '2026-01-01' }] })]
  const submitted = []
  const downloaded = []
  handle = async (url, init, mode) => {
    if (init.method === 'POST') {
      submitted.push(JSON.parse(init.body))
      const report = { version: 3, kind: 'draft', created_at: '2026-01-02' }
      records = [{ ...records[0], revision: 8, reports: [report, ...records[0].reports] }]
      return report
    }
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
    expect(button('正式报告').attributes('aria-pressed')).toBe('true')
    await button('生成 Word 报告').trigger('click')
    expect(submitted).toEqual([])
    expect(wrapper.get('dialog[open]').text()).toContain('确认生成正式报告')
    await button('取消').trigger('click')
    await button('草稿').trigger('click')
    await button('生成 Word 报告').trigger('click')
    await flushPromises()
    expect(submitted).toEqual([{ kind: 'draft', reviewed: true, revision: 7, client_request_id: expect.any(String) }])
    expect(wrapper.text()).toContain('下载中断')
    await button('业务版 Word').trigger('click')
    await flushPromises()
    expect(downloaded).toEqual(Array(2).fill([root + '/a/reports/3/business', 'blob']))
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
  expect(button('生成 Word 报告')).toBeUndefined()
})

test('analysis shows computed evidence and saves questions against the current revision', async () => {
  const analysis = { fingerprint: 'first', metrics: [{ id: 'm1', label: '营业收入', value: '200.00', unit: '元',
    period: '2025', formula: '原件金额统一为元', inputs: [], evidence_ids: [] }],
    monthly: [], parties: [], counts: { transactions: 1, invoices: 0 },
    questions: [{ key: 'q', title: '征信及司法风险', reason: '逾期记录', text: '', evidence_ids: [], status: '待核实' }],
    chapters: [{ key: '财务经营状况整体评价', base: '营业收入 200 元', text: '', evidence_ids: [], confirmed: false }] }
  records = [blank('a', { phase: 'review', analysis, draft_ready: true, revision: 7 })]
  const saved = []
  handle = async (url, init) => {
    if (url.includes('/details/transactions')) return { revision: 7, more: false, items: [
      { id: 't', category: '待分类', date: '2025-01-01', amount: '12', other: '样例商户' }] }
    if (url.endsWith('/analysis')) { saved.push(JSON.parse(init.body)); return records[0] }
    throw Error(url)
  }
  await show()
  expect(wrapper.get('[aria-current=step]').text()).toContain('企业分析')
  await wrapper.get('.metrics button').trigger('click')
  expect(wrapper.get('dialog').text()).toContain('原件金额统一为元')
  await wrapper.get('dialog [aria-label="关闭弹窗"]').trigger('click')
  await button('银行流水 1').trigger('click')
  await flushPromises()
  expect(wrapper.get('dialog').text()).toContain('样例商户')
  await button('经营回款').trigger('click')
  await flushPromises()
  expect(saved[0]).toMatchObject({ kind: 'transaction', key: 't', revision: 7, text: '经营回款' })
  await wrapper.get('dialog [aria-label="关闭弹窗"]').trigger('click')
  await button('已说明').trigger('click')
  await wrapper.get('[aria-label="征信及司法风险调查说明"]').setValue('已查原件')
  await button('保存调查说明').trigger('click')
  await flushPromises()
  expect(saved[1]).toMatchObject({ kind: 'question', revision: 7, status: '已说明', text: '已查原件' })
  await button('调查复核').trigger('click')
  await button('进入报告确认').trigger('click')
  expect(wrapper.get('[aria-label="报告预览"]').text()).toContain('逾期记录')
})

test('one shared model selector drives recognition without per-file modes', async () => {
  records = [blank('b', { materials: [{ id: 'p', file_name: '合成扫描件.pdf', included: true,
    status: 'pending', size_bytes: 123, suffix: 'pdf' }] })]
  let saved
  handle = async (url, init) => {
    if (url === '/api/v1/models') return { default_model_id: 'default', models: [
      { id: 'default', label: '网关模型' }, { id: 'ollama-qwen35-9b', label: '本地 · qwen3.5:9b' },
      { id: 'ollama-gemma4-e4b', label: '本地 · gemma4:e4b' },
    ] }
    if (url === root + '/b/runs') saved = JSON.parse(init.body)
    return { run_id: 'r', status: 'running' }
  }
  await show({}, false)
  expect(button('自动选择')).toBeUndefined()
  expect(button('未分类')).toBeDefined()
  const picker = wrapper.get('.model-picker')
  expect(picker.element.nextElementSibling.textContent).toContain('开始识别')
  await picker.get('summary').trigger('click')
  await button('本地 · gemma4:e4b').trigger('click')
  await button('开始识别').trigger('click')
  await flushPromises()
  expect(saved).toMatchObject({ model_id: 'ollama-gemma4-e4b', action: 'recognize', revision: 0 })
})
