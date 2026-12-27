// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'
import BasicPanel from '../../../src/client/features/due-diligence/basic-diligence/BasicPanel.vue'
import CrossValidationPanel from '../../../src/client/features/due-diligence/cross-validation/CrossValidationPanel.vue'
import { reviewPage } from '../../../src/client/features/due-diligence/api'
vi.mock('../../../src/client/features/due-diligence/api', () => ({reviewPage:vi.fn()}))
HTMLDialogElement.prototype.showModal ??= function () {this.open=true}
HTMLDialogElement.prototype.close ??= function () {this.open=false}
let wrapper
afterEach(()=>{wrapper?.unmount();vi.clearAllMocks()})
const record={id:'a', revision:3, company_name:'示例有限公司', materials:[], modules:{}}
const item={id:'i',version:'v',review:'未复核',reason:''}
async function click(label) {
  const button=wrapper.findAll('button').find(b=>b.text()===label)
  expect(button,label).toBeTruthy()
  await button.trigger('click')
  await flushPromises()
}
test('基础档案选择来源，校验空意见，失败可重试',async()=>{
  const save=vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true)
  const fields=[{...item,key:'注册资本',label:'注册资本',group:'company',value:'',conflict:true,options:[{id:'a',file:'执照',value:'1000万元'},{id:'b',file:'章程',value:'800万元'}]}]
  const basic_diligence={fields, totals:[],warnings:[],missing:[],count:2,conflicts:1}
  reviewPage.mockResolvedValue({revision:3,total:0,items:[]})
  wrapper=mount(BasicPanel,{attachTo:document.body,props:{record:{...record,modules:{basic_diligence}},save,disabled:false}})
  await click('处理冲突 →')
  await wrapper.get('dialog .option').trigger('click')
  await click('保存复核')
  expect(save).not.toHaveBeenCalled()
  const textarea=wrapper.get('textarea')
  expect(document.activeElement).toBe(textarea.element)
  await textarea.setValue('登记变更')
  await click('保存复核')
  expect(wrapper.get('dialog').text()).toContain('保存失败')
  expect(textarea.element.value).toBe('登记变更')
  await click('保存复核')
  expect(save.mock.calls[1][0].review_actions[0]).toMatchObject({op:'basic.confirm_field',id:'i',version:'v',reason:'登记变更',evidence_id:'a'})
  expect(wrapper.find('dialog').exists()).toBe(false)
  await click('股权结构')
  expect(reviewPage.mock.lastCall[1].kind).toBe('basic_shareholders')
})
test('交叉校验筛选、定位、取消、要求补件',async()=>{
  const save=vi.fn().mockResolvedValue(true)
  const summary={overview:{rule_count:30,total:30,counts:{存在差异:1},periods:['2025']},categories:{F:'授信需求'},review_summary:{未复核:30},warnings:[],missing:[]}
  const row={...item,title:'申请与建档金额',code:'F01',status:'存在差异',sources:[{label:'建档',value:'100',unit:'元'}],difference:'20.00',rate:'25.00'}
  reviewPage.mockResolvedValue({revision:3,total:1,items:[row]})
  wrapper=mount(CrossValidationPanel,{props:{active:true,record,save,summary,disabled:false}})
  await flushPromises()
  await click('查看校验清单')
  await click('授信需求')
  expect(reviewPage.mock.lastCall[1]).toMatchObject({kind:'validation_items',category:'F'})
  await click('查看详情 →')
  expect(wrapper.text()).toContain('差额 20.00 元')
  await click('基础尽调')
  expect(wrapper.emitted('jump')[0]).toEqual(['基础尽调'])
  await click('复核事项')
  await click('取消')
  expect(save).not.toHaveBeenCalled()
  await click('复核事项')
  await click('要求补件')
  await wrapper.get('textarea').setValue('需签章申请书')
  await click('保存复核')
  expect(save.mock.calls[0][0].review_actions[0]).toMatchObject({op:'validation.request_material',version:'v',reason:'需签章申请书'})
})
