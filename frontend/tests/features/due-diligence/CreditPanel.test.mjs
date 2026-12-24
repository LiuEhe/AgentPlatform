// @vitest-environment jsdom
import { afterEach, expect, test, vi } from 'vitest'
import { mount,flushPromises } from '@vue/test-utils'
import CreditPanel from '../../../src/client/features/due-diligence/credit-report/CreditPanel.vue'
import {creditPage} from '../../../src/client/features/due-diligence/api'
vi.mock('../../../src/client/features/due-diligence/api',()=>({creditPage:vi.fn()}))
HTMLDialogElement.prototype.showModal ??= function () {this.open=true}
HTMLDialogElement.prototype.close ??= function () {this.open=false}
let wrapper
afterEach(()=>{wrapper.unmount();vi.resetAllMocks()})
const subject={id:'s01',name:'合成企业',roles:['申请企业'],person:false,bound:true,authorized:true,eligible:true,report_id:'r3',reports:[],choices:[],metrics:{balance:'1200000.00'},warnings:[],pending:{high:1},basis_version:'v3'}
const data={subjects:[subject,{...subject,id:'s02',person:true,name:'李**',authorized:false,roles:['实控人'],reason:'授权待核实'}],authorizations:[],policy:{}}
function show(){
 const save=vi.fn().mockResolvedValue(true)
 wrapper=mount(CreditPanel,{props:{record:{id:'x',revision:7,materials:[],modules:{credit_report:data}},data,save,disabled:false}})
 return save
}
const click=async(label)=>{await wrapper.findAll('button').find(b=>b.text().includes(label)).trigger('click');await flushPromises()}
test('高风险单条复核校验并带依据版本保存',async()=>{
 const save=show()
 creditPage.mockResolvedValue({revision:7,total:1,items:[{id:'h1',label:'当前逾期',basis_version:'v7',state:'pending',severity:'high'}]})
 await click('风险核验')
 expect(wrapper.text()).toContain('当前逾期')
 await click('填写调查意见')
 await wrapper.get('form').trigger('submit')
 expect(wrapper.get('[role=alert]').text()).toContain('请填写')
 expect(save).not.toHaveBeenCalled()
 await wrapper.get('textarea').setValue('已核实回执')
 await wrapper.get('form').trigger('submit')
 expect(save).toHaveBeenCalledWith({review_actions:[{subject_id:'s01',kind:'credit_review_risks',opinion:'已核实回执',items:[{id:'h1',basis_version:'v7'}]}]})
})
test('切换至未授权人员后终止旧请求，旧主体数据不再展示',async()=>{
 let release
 creditPage.mockImplementation(()=>new Promise(resolve=>{release=resolve}))
 show()
 await click('账户明细')
 await click('李**')
 expect(creditPage.mock.calls[0][2].aborted).toBe(true)
 release({revision:7,total:1,items:[{account:'旧主体'}]})
 await flushPromises()
 expect(wrapper.text()).not.toContain('旧主体')
 expect(wrapper.text()).toContain('授权待核实')
})
test('未核授权时不发明细请求，必须登记依据',async()=>{
 const save=show()
 await click('李**')
 await click('主体与授权')
 await click('核实授权')
 await wrapper.get('form').trigger('submit')
 expect(wrapper.text()).toContain('请填写完整的授权依据')
 expect(save).not.toHaveBeenCalled()
 expect(creditPage).not.toHaveBeenCalled()
})
test('履约矩阵只对有记录的月份打开当前版本依据',async()=>{
 show()
 creditPage.mockResolvedValueOnce({revision:7,total:1,items:[{id:'a',report_id:'r3',account:'••••4567',cells:[
   {month:'2025-11',status:'未披露',evidence_ids:[]},
   {month:'2025-12',status:'正常',evidence_ids:['e3']},
 ]}]})
 creditPage.mockResolvedValueOnce({revision:7,total:1,items:[{id:'e3',locator:'第 3 页',fields:{还款状态:'正常'}}]})
 await click('履约与查询')
 expect(creditPage.mock.calls[0][1].kind).toBe('credit_grid')
 expect(wrapper.get('table').findAll('button')).toHaveLength(1)
 await click('正常')
 expect(creditPage.mock.calls[1][1]).toMatchObject({kind:'credit_evidence',report_id:'r3',subject_id:'s01',evidence_ids:['e3']})
 expect(wrapper.text()).toContain('第 3 页')
})
test('批量复核中风险按条传递依据版本',async()=>{
 const save=show()
 creditPage.mockResolvedValue({revision:7,total:2,items:['a','b'].map(id=>({id,label:'历史逾期',basis_version:id+'v',state:'pending',severity:'medium'}))})
 await click('风险核验')
 for(const box of wrapper.findAll('input[type=checkbox]')) await box.setValue(true)
 await click('批量确认')
 await wrapper.get('form').trigger('submit')
 expect(save.mock.calls[0][0].review_actions[0].items).toEqual([{id:'a',basis_version:'av'},{id:'b',basis_version:'bv'}])
})
