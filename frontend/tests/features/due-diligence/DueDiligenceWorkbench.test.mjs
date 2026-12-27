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
  phase: 'collecting', revision: 0, customer_manager: '王经理', materials: [], fields: {}, evidence: [], issues: [],
  layout: { cover: Array.from({ length: 45 }, (_, i) => i === 7 ? [{key:'授信单位',kind:'text'}] : [{text:'报告'}]),
    table: {columns:[1],rows:[[{width:1,height:1,blocks:[{parts:[{key:'风险分析',kind:'text'},{key:'is_新增',kind:'check'}]}]}]]} },
  draft: {values:{授信单位:company},manual:{},automatic:{授信单位:company},references:{},origins:{},conflicts:{},stale:{}}, active_run_id: null, ...extra })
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

test('the category picker shows disabled entries and omits mock credit', async () => {
  records = [blank('a', {
    material_types: { M24: '项目类', M31: '授信申请与审批材料', M49: '司法及公共风险查询', M67: '用电信息', M05: '身份证' },
    selectable_material_types: ['M05', 'M67','M31','M49'],
    materials: [{ id: 'm', file_name: '合成材料.pdf', suffix: 'pdf', size_bytes: 1000,
      included: true, status: 'pending', type_id: null }],
  })]
  await show()
  await button('未分类').trigger('click')
  const dialog = wrapper.get('dialog[open]')
  const choices = dialog.findAll('.dd-category-options button')
  expect(choices.map(choice => [choice.text(), choice.element.disabled])).toEqual([
    ['身份证', false], ['用电信息', false], ['授信申请与审批材料', false], ['司法及公共风险查询', false], ['项目类',true],
  ])
  await dialog.get('input').setValue('M24')
  expect(dialog.get('.dd-category-options button').element.disabled).toBe(true)
  await dialog.get('[aria-label="关闭弹窗"]').trigger('click')
  expect(wrapper.text()).not.toContain('模拟征信')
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
  const input = wrapper.findAll('input[type=file]').at(-1)
  Object.defineProperty(input.element, 'files', { value: [new File(['sample'], '合成申请书.pdf')] })
  await input.trigger('change')
  expect(wrapper.text()).toContain('合成申请书.pdf')
  expect(requests).toEqual([])
  await wrapper.get('[name=company_name]').setValue(company)
  await wrapper.get('[name=customer_manager]').setValue('王经理')
  await wrapper.get('[name=amount_wan]').setValue('50.00')
  await wrapper.get('input[name=loan_type][value="流动资金贷款"]').setValue()
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(requests).toEqual([root, root + '/new/materials'])
  expect(wrapper.get('[aria-current=step]').text()).toContain('材料识别')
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

test.each([['png', 'image/png'], ['jpeg', 'image/jpeg']])('previews the original %s image', async (suffix, mime) => {
  const file = { id: 'm', file_name: '合成图片.' + suffix, suffix, size_bytes: 123, included: true, status: 'pending' }
  records = [blank('a', { materials: [file] })]
  const makeUrl = vi.fn(() => 'blob:preview')
  const release = vi.fn()
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL = makeUrl
    static revokeObjectURL = release
  })
  try {
    handle = async url => {
      expect(url).toBe(root + '/a/materials/m/original')
      return new Blob(['sample'])
    }
    await show()
    await button(file.file_name).trigger('click')
    await flushPromises()
    expect(wrapper.get('.dd-original-image').attributes('src')).toBe('blob:preview')
    expect(makeUrl.mock.calls[0][0].type).toBe(mime)
    await wrapper.get('[aria-label="关闭弹窗"]').trigger('click')
    expect(release).toHaveBeenCalledWith('blob:preview')
  } finally {
    vi.unstubAllGlobals()
  }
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
    if (file.name === '样本.xlsx' && uploaded.length === 6) throw Error('连接中断')
    return { id: file.name }
  }
  await show()
  const input = wrapper.findAll('input[type=file]').at(-1)
  Object.defineProperty(input.element, 'files', { configurable: true, value: ['docx','jpg','JPEG','png','pdf','xlsx'].map(ext => new File(['x'],'样本.'+ext)) })
  await input.trigger('change')
  await flushPromises()
  expect(uploaded).toHaveLength(6)
  await button('重试上传').trigger('click')
  await flushPromises()
  expect(uploaded.slice(6)).toEqual(['样本.xlsx'])
})

test('rejects dropped DOC and XLS before upload', async () => {
  records = [blank('a')]
  const uploaded = []
  handle = async (url, init) => {
    uploaded.push(init.body.get('file').name)
    return { id: url }
  }
  await show()
  const input = wrapper.findAll('input[type=file]').at(-1)
  Object.defineProperty(input.element, 'files', {
    configurable: true,
    value: ['doc', 'xls'].map(ext => new File(['x'], '样本.' + ext)),
  })
  await input.trigger('change')
  await flushPromises()
  expect(uploaded).toEqual([])
  expect(input.attributes('accept')).toBe('.docx,.jpg,.jpeg,.png,.pdf,.xlsx')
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

test('recognition shows intermediate progress and stays on the selected page', async () => {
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
  expect(wrapper.get('[aria-current=step]').text()).toContain('材料识别')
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
    expect(wrapper.get('[aria-current=step]').text()).toContain('材料识别')
    expect(wrapper.find('[role=progressbar]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(6000)
    expect(apiRequest.mock.calls.filter(([url]) => url === statusPath)).toHaveLength(2)
  } finally { vi.useRealTimers() }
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
  await go('材料识别')
  await button('重试识别').trigger('click')
  await flushPromises()
  expect(starts).toEqual([expect.objectContaining({ action: 'retry', material_ids: ['m'] })])
  const stop = button('停止任务')
  expect(stop.element.disabled).toBe(false)

  phase.value = 'checking'
  records = [blank('a', { phase: 'review', revision: 1, materials: [{ ...file, status: 'complete' }],
    evidence: [{ evidence_id: 'ocr1', material_id: 'm', source_field: '姓名', value: '合成姓名', locator: '图 1 OCR 行 1' }] })]
  subscribeSessionRun.mock.calls[0][2].onEvent({ event: 'done', run: { run_id: 'r', status: 'succeeded' } })
  await flushPromises()
  phase.value = 'authenticated'
  await flushPromises()

  expect(wrapper.get('[aria-current=step]').text()).toContain('材料识别')
  await go('材料识别')
  expect(wrapper.get('[aria-label="材料清单"]').text()).toContain('本轮已提取字段（1）')
  expect(wrapper.text()).not.toContain('请先登录。')
  expect(button('停止任务')).toBeUndefined()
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
  await go('材料识别')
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
  await go('材料识别')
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
  expect(button('停止任务')).toBeUndefined()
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
  expect(picker.get('fieldset').attributes('data-placement')).toBe('bottom-start')
  await picker.get('summary').trigger('click')
  await button('本地 · gemma4:e4b').trigger('click')
  await button('开始识别').trigger('click')
  await flushPromises()
  expect(saved).toMatchObject({ model_id: 'ollama-gemma4-e4b', action: 'recognize', revision: 0 })
})



test('tax preview does not write until incomplete coverage is explicitly confirmed', async () => {
  const selection = { subject_ids: ['a'], year: 2025, date_basis: 'treasury', amount_basis: 'net', tax_kinds: ['增值税'] }
  const tax = { selection, version: 'first', subjects: [{ id: 'a', name: company, tax_id: '123' }], applicant: 'a',
    kinds: ['增值税'], years: [2025], missing: ['十月待补'], warnings: [], selected_names: [company], by_kind: [], by_subject: [],
    label: '实际入退库日期 · 实缴净额', amount: '860000.00', gross: '900000.00', net: '860000.00', refund: '40000.00' }
  const c = blank('tx', { modules: { tax } })
  records = [c]
  const writes = []
  handle = async (url, init) => {
    if (url.includes('/review-items?')) {
      const params = new URL(url, 'https://example.test').searchParams
      const preview = JSON.parse(params.get('selection'))
      return { revision: 0, summary: { ...tax, version: 'second', selection: preview, amount: '900000.00' } }
    }
    writes.push(JSON.parse(init.body))
    return { ...c, revision: 1 }
  }
  await show()
  await go('草稿复核')
  await go('税务分析')
  expect(wrapper.text()).toContain('860,000.00')
  await go('实缴总额')
  await go('复核并用于报告')
  expect(writes).toHaveLength(0)
  await go('已核对主体及缺项，确认采用 900,000.00 元')
  expect(writes).toEqual([{ changes: {}, revision: 0, review_actions: [
    { op: 'tax.confirm_partial', selection: { ...selection, amount_basis: 'gross' }, version: 'second', field: '上年纳税额' },
  ] }])
})

test('bank review confirms only explicit transactions across pages', async () => {
  const account = { id: 'acc', role: 'personal', owner: '张三', masked: '••••5678', selected: true, sources: ['对账单.xlsx'],
    complete_months: [], warnings: [], count: 3, pending: 3 }
  const flow = { accounts: [account], report: {}, window: ['2025-01','2025-06'], stale: [], pending: 3, risks: [], warnings: [] }
  const c = blank('bank', { modules: { bank_flow: flow } })
  records = [c]
  const writes = []
  handle = async (url, init) => {
    const body = JSON.parse(init.body)
    if (url.endsWith('/review-items')) {
      expect(init.method).toBe('POST')
      const id = String(body.page)
      return { revision: body.revision, total: 3, page: body.page, size: 1, items: [
        { id, account_id:'acc', amount: id === '1' ? '800.10' : '-100.20', review_state:'pending',
          date:'2025-01-01', memo:'货款', other:'测试商户', category:'经营回款', linked_ids:[] },
      ] }
    }
    writes.push(body)
    return { ...c, revision: 1 }
  }
  await show()
  await go('草稿复核')
  await go('流水分析')
  await go('明细复核')
  await wrapper.get('.bank tbody input').setValue(true)
  await go('下一页')
  await wrapper.get('.bank tbody input').setValue(true)
  await go('纳入经营')
  const dialog = wrapper.get('dialog[open]')
  expect(dialog.text()).toContain('已选 2 笔 · 收入 800.10 元 · 支出 100.20 元')
  await go('确认纳入经营')
  expect(dialog.text()).toContain('请填写本次核实依据')
  expect(writes).toHaveLength(0)
  await dialog.get('input').setValue('核实个人代收凭证')
  await go('确认纳入经营')
  expect(writes).toEqual([{ revision: 0, changes: {}, review_actions: [
    { op: 'bank_flow.classify', mode:'include', transaction_ids:['1','2'], reason:'核实个人代收凭证' },
  ] }])
  expect(wrapper.find('dialog[open]').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('已选 2 笔')
})

test('splits a verified receipt, rejects excess amounts and previews revocation before saving', async () => {
  const business = { contract_count: 2, invoice_count: 0, matched: 0, unassigned: 1, invalid: 0,
    year: '', basis: 'invoice', totals: {}, stale: [], warnings: [], warning_count: 0, net_only: 0 }
  const c = blank('business', { modules: { business } })
  records = [c]
  const writes = []
  const contracts = ['A','B'].map(id => ({ id, number: id, other: '客户甲', total: '1000000.00', direction: '销售', basis: '含税' }))
  const source = { id: 'txn', version: 'v', number: '123', other: '客户甲', available: '800000.00', remaining: '100000.00',
    refs: [], candidates: ['A','B'], source_kind: 'transaction', allocations: contracts.map(c => ({
      contract_id: c.id, number: c.id, amount_yuan: c.id === 'A' ? '500000.00' : '200000.00',
    })) }
  handle = async (url, init) => {
    const body = JSON.parse(init.body)
    if (url.endsWith('/review-items')) {
      const items = body.kind === 'contracts' ? contracts : [source]
      return { revision:body.revision, total:items.length, page:1, size:12, items }
    }
    writes.push(body)
    return { ...c, revision: 1 }
  }
  await show()
  await go('草稿复核')
  await go('经营分析')
  await go('三方核验')
  await go('核实分配')
  const dialog = wrapper.get('dialog[open]')
  expect(dialog.text()).toContain('剩余 100,000.00 元')
  await dialog.get('[aria-label="B 分配金额"]').setValue('350000')
  expect(dialog.text()).toContain('超出 50,000.00 元')
  await go('确认分配')
  expect(writes).toHaveLength(0)
  await dialog.findAll('button').filter(b => b.text() === '移除')[1].trigger('click')
  expect(dialog.text()).toContain('将撤销 B 200,000.00 元')
  expect(dialog.text()).toContain('剩余 300,000.00 元')
  await dialog.get('input[maxlength="180"]').setValue('核实业务凭证')
  await go('确认分配')
  expect(writes).toEqual([{ revision:0, changes:{}, review_actions:[{ op:'business.allocate', source_id:'txn',
    source_kind:'transaction', source_version:'v', allocations:[{contract_id:'A', amount_yuan:'500000.00'}], reason:'核实业务凭证' }] }])
  expect(wrapper.find('dialog[open]').exists()).toBe(false)
})

async function go(label) {
  await button(label).trigger('click')
  await flushPromises()
}
test('direct navigation before filing retains the intake form', async () => {
  await show()
  await wrapper.get('[name=company_name]').setValue(company)
  for (const step of ['材料识别','草稿复核','报告下载']) {
    await go(step)
    expect(wrapper.get('[aria-current=step]').text()).toContain(step)
    expect(button('前往建档与材料')).toBeDefined()
  }
  await go('建档与材料')
  expect(wrapper.get('[name=company_name]').element.value).toBe(company)
})

test('flushes explicit clears, paragraphs and checkboxes together before downloading one revision', async () => {
  const c = blank('r')
  records = [c]
  const calls = []
  handle = async (url, init, mode) => {
    const body = JSON.parse(init.body)
    calls.push([url,body,mode])
    if (url.endsWith('/draft')) return {...c,revision:1,draft:{...c.draft, manual:body.changes, values:body.changes}}
    throw Error('下载失败')
  }
  await show()
  await go('草稿复核')
  expect(wrapper.get('.dd-bank-cover h2').text()).toBe('报告')
  expect(wrapper.find('.dd-bank-cover img').exists()).toBe(false)
  await wrapper.get('[aria-label="授信单位"]').setValue('')
  await wrapper.get('[aria-label="风险分析"]').setValue('复核意见')
  await wrapper.get('[aria-label="新增"]').setValue(true)
  await go('报告下载')
  expect(calls[0][1]).toEqual({revision:0,changes:{授信单位:'',风险分析:'复核意见',is_新增:'1'}})
  await go('下载报告')
  expect(calls[1]).toEqual([root+'/r/reports',{revision:1,client_request_id:expect.any(String)},'blob'])
  expect(wrapper.get('[role=alert]').text()).toContain('下载失败')
})
test('a stale save blocks navigation and preserves input on refresh', async () => {
  records=[blank('r')]
  handle=async()=>{throw new ApiError({status:409,message:'已修改'})}
  await show()
  await go('草稿复核')
  await wrapper.get('[aria-label="风险分析"]').setValue('人工值')
  await go('报告下载')
  expect(wrapper.get('[aria-current=step]').text()).toContain('草稿复核')
  await go('刷新案件')
  expect(wrapper.get('[aria-label="风险分析"]').element.value).toBe('人工值')
})

function scope(value) {
  return {
    periods: ['2025'], missing: ['2025 现金流量表'], warnings: [], risks: [], disclosures: [],
    metrics: [], modules: [{ name: '综合评价', summary: '有待核实' }],
    cells: [{ statement: '利润表', label: '营业收入', period: '2025', value, automatic: value, origin: '审计', evidence_ids: ['e'] }],
  }
}

async function reviewFinance(scopes, report_scope) {
  const finance = { report_scope, warnings: [], unassigned: [], scopes }
  records = [blank('r', { modules: { finance }, evidence: [{ evidence_id: 'note', file_name: '附注.pdf', locator: '第 3 页', text: '资产受限' }] })]
  await show()
  await go('草稿复核')
  await go('财务概览')
  return wrapper.get('[aria-label="财务分析"]')
}

test.each([['单体', '单体'], ['母公司', '母公司'], ['合并', '合并'], ['未标明:private-id', '待核实 · 文件 1']])(
  'shows the single %s scope as text and keeps period navigation', async (name, label) => {
    const panel = await reviewFinance({ [name]: { ...scope('8000万元'), periods: ['2025', '2024'] } }, name)
    expect(panel.text()).toContain('报告采用 · ' + label)
    expect(panel.text()).not.toContain('private-id')
    expect(panel.text()).not.toContain('查看口径')
    expect(button(label)).toBeUndefined()
    await go('2024')
    expect(button('2024').attributes('aria-pressed')).toBe('true')
  },
)

test.each([true, false])('keeps disclosures accessible without offering them as statements (has statements: %s)', async hasStatements => {
  const notes = { ...scope(), periods: [], cells: [], missing: [], disclosures: ['note'],
    risks: [{ message: '受限资产待核实', action: '核对披露范围', labels: [], affected: [], evidence_ids: ['note'] }] }
  const panel = await reviewFinance({ 母公司: notes, ...(hasStatements ? { 合并: scope('8000万元') } : {}) }, null)
  expect(panel.text()).not.toContain('查看口径')
  expect(button('母公司')).toBeUndefined()
  if (hasStatements) {
    expect(button('将合并用于报告')).toBeDefined()
    expect(panel.text()).not.toContain('报告采用 · 合并')
    await go('风险核验')
  } else {
    expect(panel.text()).toContain('暂无可分析的报表')
    expect(panel.text()).not.toContain('用于报告')
  }
  expect(panel.text()).toContain('附注.pdf · 第 3 页')
  expect(panel.text()).toContain('受限资产待核实')
})

test('keeps inspection local, saves the old scope first and submits only the edited fact', async () => {
  const finance = { report_scope: '合并', warnings: [], unassigned: [], scopes: { 合并: scope('12000万元'), 母公司: scope('8000万元') } }
  const c = blank('r', { modules: { finance }, evidence: [{evidence_id:'e', file_name:'审计.pdf', locator:'第 9 页', value:'8000万元'}] })
  records = [c]
  const calls = []
  handle = async (url, init) => {
    expect(url).toBe(root + '/r/draft')
    const body = JSON.parse(init.body)
    calls.push(body)
    if (body.report_scope) finance.report_scope = body.report_scope
    return { ...c, revision: calls.length, modules: { finance: { ...finance } } }
  }
  await show()
  await go('草稿复核')
  await wrapper.get('[aria-label="风险分析"]').setValue('合并风险')
  await go('财务概览')
  expect(wrapper.get('[aria-label="查看口径"]').findAll('button').map(b => b.text())).toEqual(['合并', '母公司'])
  await go('母公司')
  expect(calls).toHaveLength(0)
  await go('将母公司用于报告')
  expect(calls).toEqual([{ revision: 0, changes: {风险分析:'合并风险'} }, {revision:1,changes:{},report_scope:'母公司'}])
  await go('三大报表')
  await wrapper.get('[aria-label="2025 营业收入 8000万元 审计"]').trigger('click')
  expect(wrapper.get('dialog').text()).toContain('第 9 页')
  await wrapper.get('dialog input').setValue('8200')
  await go('保存并复算')
  expect(calls[2]).toEqual({ revision:2, changes:{}, finance_edits:[{scope:'母公司',statement:'利润表',period:'2025',label:'营业收入',operation:'set',value:'8200'}] })
  await go('合并')
  await go('报告下载')
  expect(wrapper.text()).toContain('报告采用 · 母公司')
  expect(calls).toHaveLength(3)
})
