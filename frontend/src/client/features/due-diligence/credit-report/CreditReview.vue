<script setup lang="ts">
import { reactive, ref, nextTick } from 'vue'
import CaseDialog from '../CaseDialog.vue'
import type { CaseView, SaveReview } from '../types'
import type { Subject } from './types'
const props=defineProps<{record:CaseView;s:Subject;kind:string;title:string;payload:Record<string,unknown>;save:SaveReview;disabled:boolean}>()
const emit=defineEmits<{close:[]}>()
const data=props.record.modules.credit_report!
const policy=reactive({...data.policy})
const settings:Record<string,string>={enterprise_days:'企业报告有效天数',personal_days:'个人报告有效天数',institutions:'融资机构数',queries:'审批查询次数',window:'查询观察天数',concentration:'单家借款集中度（%）',tolerance_cents:'借款差额容差（分）'}
const auth=reactive({document:'',reference:'',agency:'',scope:'',purpose:'',since:'',until:'',external:false})
const split=reactive({principal:'',interest:'',fee:'0'})
const roles=ref([...props.s.roles])
const target=ref('')
const explanation=ref('')
const note=ref(props.s.section)
const problem=ref('')
const value=ref('')
const form=ref<HTMLFormElement>()
const saving=ref(false)
const revision=props.record.revision
const nameOf=(mid:string)=>props.record.materials.find(m=>m.id===mid)?.file_name
function close(){ if(!saving.value)emit('close') }
async function confirm(){
  const {s,kind,payload}=props
  if(saving.value)return
  const fields: Record<string,unknown>={...payload}
  delete fields.requireOpinion
  problem.value=''
  if(props.record.revision!==revision)problem.value='案件已更新，请核对最新内容后再提交。'
  else if(kind==='authorize'){
    Object.assign(fields,auth,{document:auth.document||null})
    if(!auth.agency.trim()||!auth.purpose.trim()||!auth.scope.trim()||(!auth.document&&!auth.reference.trim()))problem.value='请填写完整的授权依据、机构、用途和范围。'
    else if(![auth.since,auth.until].every(d=>/^\d{4}-\d\d-\d\d$/.test(d))||auth.since>auth.until)problem.value='有效期请按 YYYY-MM-DD 填写，开始日期不能晚于截止日期。'
  }else if(kind==='bind_subject'){
    if(!roles.value.length)problem.value='请选择实际角色。'
    Object.assign(fields,{roles:roles.value,target:target.value||null})
  }else if(kind==='policy'){
    Object.assign(fields,policy)
    if(Object.values(policy).some(x=>!Number.isInteger(x)||x<0)||!policy.window)problem.value='请填写非负整数，查询窗口至少一天。'
  }else if(kind==='confirm_section'){
    fields.text=note.value
    if(!note.value.trim())problem.value='请填写要写入报告的摘要。'
  }else if(kind==='correct_fact')fields.value=value.value
  else if(kind==='split_payment')Object.assign(fields,split)
  if(!problem.value&&payload.requireOpinion!==false&&!['policy','revoke','confirm_section','revoke_section'].includes(kind)&&!explanation.value.trim())problem.value='请填写调查意见或核实依据。'
  if(problem.value){await nextTick();form.value?.querySelector<HTMLElement>('[role=alert]')?.focus();return}
  saving.value=true
  try{
    if(await props.save({review_actions:[{kind:'credit_'+kind,subject_id:s.id,opinion:explanation.value,...fields}]}))emit('close')
    else problem.value='未能保存，请核实数据、依据和案件版本。输入已保留。'
  }finally{saving.value=false}
}
</script>
<template>
  <CaseDialog :title="title" @close="close">
    <form ref="form" class="dd-form" novalidate @submit.prevent="confirm">
      <strong>{{ s.name }} · {{ s.roles.join(' / ') || '角色待确认' }}</strong>
      <template v-if="kind==='bind_subject'">
        <div class="dd-actions"><label v-for="r in s.person?['实际控制人','法定代表人','自然人股东','自然人保证人']:['申请企业']" :key="r"><input v-model="roles" type="checkbox" :value="r"> {{ r }}</label></div>
        <label v-for="t in data.subjects.filter(t=>t.bound && t.person===s.person && t.id!==s.id)" :key="t.id"><input v-model="target" type="radio" :value="t.id">关联 {{ t.name }} · {{ t.roles.join(' / ') }}</label>
        <label><input v-model="target" type="radio" value="">独立主体</label>
      </template>
      <template v-else-if="kind==='authorize'">
        <label v-for="o in data.authorizations.filter(a=>s.choices.includes(a.id))" :key="o.id"><input v-model="auth.document" type="radio" :value="o.id" @change="auth.reference=''">{{ nameOf(o.material_id) }} · {{ Object.values(o.fields).filter(Boolean).join(' / ') }}</label>
        <label><input v-model="auth.document" type="radio" value="">登记已核实的外部授权</label>
        <input v-if="!auth.document" v-model="auth.reference" placeholder="归档编号" aria-label="归档编号">
        <input v-model="auth.agency" placeholder="被授权机构" aria-label="被授权机构">
        <input v-model="auth.purpose" placeholder="查询用途" aria-label="查询用途">
        <input v-model="auth.scope" placeholder="授权范围" aria-label="授权范围">
        <input v-model="auth.since" placeholder="生效日 YYYY-MM-DD" aria-label="生效日">
        <input v-model="auth.until" placeholder="有效至 YYYY-MM-DD" aria-label="截止日">
        <label><input v-model="auth.external" type="checkbox">已核实允许外部模型处理原文与页面图像</label>
      </template>
      <template v-else-if="kind==='policy'">
        <p>本案复核参数 · 0 表示未设置阈值</p>
        <label v-for="(label,k) in settings" :key="k">{{label}} <input v-model.number="policy[k]" inputmode="numeric"></label>
      </template>
      <template v-else-if="kind==='split_payment'">
        <input v-model="split.principal" placeholder="本金（元）" aria-label="本金">
        <input v-model="split.interest" placeholder="利息（元）" aria-label="利息">
        <label>费用（元） <input v-model="split.fee"></label>
      </template>
      <input v-else-if="kind==='correct_fact'" v-model="value" aria-label="修订金额" placeholder="核实金额，注明元或万元">
      <textarea v-else-if="kind==='confirm_section'" v-model="note" rows="5" aria-label="风险摘要" maxlength="3000" />
      <p v-else-if="kind==='revoke'">撤销后将停止使用该主体的报告，并从分析与导出中移除相关内容。</p>
      <textarea v-if="!['policy','revoke','confirm_section','revoke_section'].includes(kind)" v-model="explanation" aria-label="调查意见或核实依据" placeholder="调查意见或核实依据" maxlength="500" rows="3" />
      <p v-if="problem" class="field-error" role="alert" tabindex="-1">{{ problem }}</p>
      <div class="dd-actions"><button class="button button-primary" :disabled="disabled||saving">确认保存</button><button class="button" type="button" @click="close">取消</button></div>
    </form>
  </CaseDialog>
</template>
