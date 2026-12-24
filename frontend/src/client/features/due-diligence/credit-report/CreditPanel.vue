<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import CaseDialog from '../CaseDialog.vue'
import MaterialPreview from '../MaterialPreview.vue'
import ReviewTabs from '../ReviewTabs.vue'
import CreditReview from './CreditReview.vue'
import { creditPage } from '../api'
import { errorMessage, type CaseView, type SaveReview } from '../types'
import type { Row, Summary } from './types'
const props=defineProps<{record:CaseView;data:Summary;disabled:boolean;save:SaveReview}>()
defineEmits<{materials:[]}>()
const preview=ref<{material:CaseView['materials'][number]; locator:string}>()
function viewSource(row:Row){
  const mid=s.value?.reports.find(v=>v.id===row.report_id)?.material_id
  const material=props.record.materials.find(m=>m.id===mid)
  if(material&&s.value?.authorized) preview.value={material,locator:row.locator?.split(' · 行 ')[0]??''}
}
const tab=ref('概览')
const tabs=['概览','主体与授权','账户明细','履约与查询','历史趋势','交叉核验','风险核验','原文依据']
const selected=ref('')
const s=computed(()=>props.data.subjects.find(a=>a.id===selected.value)??props.data.subjects[0])
const pages:Record<string,string>={'账户明细':'accounts','履约与查询':'grid','交叉核验':'checks','风险核验':'risks','原文依据':'evidence'}
const kind=ref('')
const page=ref(1)
const total=ref(0)
const rows=ref<Row[]>([])
const loading=ref(false)
const issue=ref('')
const refresh=ref(0)
const ids=ref<string[]>([])
const evidence=ref<string[]>([])
const source=ref('')
const level:Record<string,string>={high:'高风险',medium:'中风险',info:'提示'}
const names:Record<string,string>={accounts:'借款与额度',guarantees:'担保责任',grid:'近24个月',months:'月度还款',inquiries:'查询记录'}
const labels:Record<string,string>={institution:'金融机构',account:'账户',business:'业务',balance:'余额（元）',limit:'额度（元）',used:'已用（元）',status:'状态',overdue:'逾期（元）',classification:'分类',end:'到期日',bucket:'到期分布',as_of:'数据截至日',party:'被担保主体',method:'方式',month:'月份',due:'应还',paid:'实还',date:'查询日',reason:'原因',locator:'原文位置'}
const columns=computed(()=>Object.keys(labels).filter(k=>rows.value.some(x=>k in x)))
const dialog=ref<{title:string;kind:string;payload:Record<string,unknown>}>()
function show(title:string,kind:string,payload:Record<string,unknown>={}){
  dialog.value={title,kind,payload}
}
function act(title:string,kind:string,payload:Record<string,unknown>={}){
  show(title,kind,{basis_version:s.value?.basis_version,...payload})
}
function examine(items:Row[]){
  show(items.length>1?'批量复核中风险':'填写调查意见','review_risks',{requireOpinion:items.some(r=>r.severity==='high'),items:items.map(r=>({id:r.id,basis_version:r.basis_version}))})
}
function original(row:Row){
  tab.value='原文依据'
  evidence.value=row.evidence_ids??[]
  source.value=row.report_id||s.value?.report_id||''
}
function file(mid:string){return props.record.materials.find(m=>m.id===mid)?.file_name}
const amount=(value:unknown)=>value==null||value===''?'—':Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
function display(row:Row,column:string){return (row as unknown as Record<string,string>)[column]||'—'}
watch([tab,()=>s.value?.id],()=>{
  kind.value=pages[tab.value]??''
  evidence.value=[]
  source.value=''
  page.value=1
},{flush:'sync',immediate:true})
watch([()=>s.value?.id,()=>props.record.revision,tab],()=>{preview.value=undefined})
watch(kind,()=>{page.value=1},{flush:'sync'})
watch([kind,page,()=>s.value?.id,()=>props.record.revision,refresh,evidence,source],async(_,__,cleanup)=>{
  rows.value=[]
  total.value=0
  ids.value=[]
  issue.value=''
  loading.value=false
  const p=s.value
  if(!kind.value||!p?.authorized)return
  const ctrl=new AbortController()
  cleanup(()=>ctrl.abort())
  loading.value=true
  try{
    const filters={kind:'credit_'+kind.value,subject_id:p.id,report_id:source.value||p.report_id||null,page:page.value,size:25,evidence_ids:evidence.value}
    const res=await creditPage(props.record,filters,ctrl.signal)
    if(ctrl.signal.aborted||res.revision!==props.record.revision)return
    rows.value=res.items
    total.value=res.total
  }catch(error){if(!ctrl.signal.aborted)issue.value=errorMessage(error)}
  finally{if(!ctrl.signal.aborted)loading.value=false}
},{immediate:true})
const facts:Record<string,string>={limit:'授信合计（元）',used:'已用（元）',usage:'使用率（%）',institutions:'融资机构数',concentration:'最大机构占比（%）',top_three:'前三机构占比（%）',overdue_accounts:'逾期账户数',overdue_account_months:'逾期账户月数',guarantees:'担保记录',months:'近24个月有记录',overdue_months:'逾期自然月',longest:'最长连续逾期月',inquiries:'查询记录'}
const editable=['余额','额度','汇总余额','已用','当前逾期','逾期','担保余额','本金','利息','费用']
</script>
<template>
  <section class="dd-card credit">
    <template v-if="s">
      <header class="dd-card-title">
        <div><h2>{{s.name}} · {{s.roles.join(' / ')||'角色待确认'}}</h2>
          <p class="small muted">{{s.reports.length}} 份报告　出具日 {{s.issued||'待核实'}}　数据截至 {{s.as_of||'未披露'}}　{{s.authorized?'授权已核实':'授权待核'}}</p></div>
        <div class="dd-actions"><button class="text-button" :disabled="disabled" @click="show('复核参数','policy')">复核参数</button><button class="text-button" @click="tab='主体与授权'">管理主体 →</button></div>
      </header>
      <div v-if="data.subjects.length>1" class="dd-actions">
        <button v-for="(a,i) in data.subjects" :key="a.id" class="button" :aria-pressed="s.id===a.id" @click="selected=a.id">{{i+1}} · {{ a.name }} {{a.authorized?'':'待核'}}</button>
      </div>
      <ReviewTabs v-model="tab" label="征信分析内容" secondary :items="tabs"/>
      <div v-if="s.reason || s.warnings.length" class="dd-notice flag">
        <strong>{{s.reason}}</strong><p v-for="warning in s.warnings" :key="warning">{{warning}}</p>
        <button v-if="s.expired" class="text-button" :disabled="disabled" @click="show('确认采用超期报告','accept_stale',{report_id:s.report_id,basis_version:s.expiry_basis})">核实后采用</button>
        <button v-if="tab!=='主体与授权'" class="text-button" @click="tab='主体与授权'">检查依据 →</button>
      </div>
      <template v-if="tab==='主体与授权'">
        <div class="dd-actions">
          <button class="button" :disabled="disabled||s.conflict" @click="show('核实身份与角色','bind_subject')">核实角色</button>
          <button v-if="!s.authorized" class="button button-primary" :disabled="disabled||!s.bound||s.conflict" @click="show('核实授权','authorize')">核实授权</button>
          <button v-else class="button" :disabled="disabled" @click="show('撤销征信授权','revoke')">撤销授权</button>
          <button class="text-button" @click="$emit('materials')">补传材料或重新识别 →</button>
        </div>
        <p v-if="s.authorized" class="small muted">本地模型优先 · {{s.external?'允许按授权范围切换外部模型':'仅限本地处理'}}。如需模型补提取，请在材料识别中重试对应报告。</p>
      </template>
      <template v-if="tab==='主体与授权'||tab==='历史趋势'">
        <article v-for="v in s.reports" :key="v.id" class="dd-row">
          <div class="dd-card-title"><strong>{{v.selected?'当前采用 · ':''}}{{file(v.material_id)}}</strong>
            <button v-if="!v.selected&&s.authorized&&v.issued" class="text-button" :disabled="disabled" @click="show('选择报告版本','select_report',{report_id:v.id})">采用此版本</button>
          </div>
          <p>出具 {{v.issued||'待核'}}　数据截至 {{v.as_of||'待核'}}　{{v.warnings.join(' · ')}}</p>
          <p v-if="s.authorized">余额 {{amount(v.balance)}} 元　授信 {{amount(v.limit)}} 元　机构 {{v.institutions??'—'}} 家</p>
          <p v-if="v.change">当前较该期变化 {{amount(v.change)}} 元　{{v.rate??'—'}} %</p>
          <details v-if="v.processing?.length"><summary>识别状态</summary><p v-for="(x,i) in v.processing" :key="i">{{x.locator}} · {{x.provider}}</p></details>
          <button v-if="s.authorized" class="text-button" @click="tab='原文依据';source=v.id">查看该版依据 →</button>
        </article>
      </template>
      <template v-else-if="s.authorized && s.version_conflict && tab==='概览'">
        <strong>同日各版一致的指标</strong>
        <div class="facts">
          <span>借款余额（元）<b>{{amount(s.metrics.balance)}}</b></span>
          <span v-for="(label,k) in facts" :key="k">{{label}}　<b>{{s.metrics[k]??'—'}}</b></span>
        </div>
        <button class="text-button" @click="tab='历史趋势'">逐版核对并选择 →</button>
      </template>
      <template v-else-if="s.authorized && (s.report_id || (source && kind==='evidence'))">
        <template v-if="tab==='概览'">
          <div class="metrics">
            <button @click="tab='账户明细'">借款余额（元）<strong>{{amount(s.metrics.balance)}}</strong></button>
            <button @click="tab='账户明细'">未结清账户<strong>{{s.metrics.count??'—'}}</strong></button>
            <button @click="tab='风险核验'">高风险待复核<strong>{{s.pending?.high||0}}</strong></button>
            <button @click="tab='风险核验'">中风险待复核<strong>{{s.pending?.medium||0}}</strong></button>
          </div>
          <div class="facts"><span v-for="(label,k) in facts" :key="k">{{label}}　<b>{{['limit','used'].includes(k)?amount(s.metrics[k]):s.metrics[k]??'—'}}</b></span></div>
          <div v-for="name in ['maturity','classes']" :key="name" class="dd-actions">
            <strong>{{name==='maturity'?'到期本金（元）':'贷款分类'}}</strong>
            <span v-for="(val,k) in (s.metrics[name] as Record<string,string>)" :key="k">{{k}} · {{name==='maturity'?amount(val):val}}</span>
          </div>
          <div v-if="s.check" class="dd-card-title dd-row"><span>{{s.check.reason||'还原后余额 '+amount(s.check.restored)+' 元，差额 '+amount(s.check.difference)+' 元'}}</span><button class="text-button" @click="tab='交叉核验'">查看计算与凭证 →</button></div>
          <p class="small muted" v-if="Object.entries(data.policy).some(([k,v])=>k!=='window'&&!v)">
            未配置的复核参数仅展示事实。<button class="text-button" :disabled="disabled" @click="show('复核参数','policy')">查看参数</button>
          </p>
          <article v-if="s.evaluation" class="dd-row">
            <strong>AI 调查建议 · {{s.evaluation.provider}}</strong>
            <p>事实依据　{{s.evaluation.facts.join('、')}}</p>
            <p>可能影响　{{s.evaluation.impact}}</p>
            <p>待核问题　{{s.evaluation.questions}}</p>
            <p>建议补件　{{s.evaluation.text}}</p>
          </article>
          <p v-else class="dd-row">AI 调查建议待生成，已保留可核实的规则分析。</p>
        </template>
        <template v-else>
          <div v-if="['账户明细','履约与查询'].includes(tab)" class="dd-actions">
            <button v-for="i in tab==='账户明细'?['accounts','guarantees']:['grid','months','inquiries']" :key="i" class="button" :aria-pressed="kind===i" @click="kind=i">{{names[i]}}</button>
          </div>
          <div v-if="kind==='inquiries'" class="dd-actions">
            <span v-for="(count,reason) in (s.metrics.queries_by_type as Record<string,number>)" :key="reason">{{reason}} · {{count}} 次</span>
          </div>
          <p v-if="loading" role="status">正在核对明细…</p>
          <p v-else-if="issue" class="field-error">{{issue}} <button class="text-button" @click="refresh++">重试</button></p>
          <template v-else-if="kind==='risks'">
            <button v-if="ids.length" class="button" :disabled="disabled" @click="examine(rows.filter(r=>ids.includes(r.id)))">批量确认 {{ids.length}} 项中风险</button>
            <article v-for="r in rows" :key="r.id" class="dd-row">
              <div class="dd-card-title">
                <label><input v-if="r.severity==='medium'&&r.state==='pending'" v-model="ids" type="checkbox" :value="r.id">
                  <strong>{{level[r.severity!]}} · {{r.state==='confirmed'?'已复核':r.state==='pending'?'待复核':'仅提示'}}</strong>　{{r.label}}</label>
                <div class="dd-actions"><button class="text-button" @click="original(r)">核对依据</button><button v-if="r.state==='pending'" class="button" :disabled="disabled" @click="examine([r])">填写调查意见</button></div>
              </div>
              <p v-if="r.opinion">{{r.opinion}}</p>
            </article>
            <div class="dd-row">
              <strong>风险摘要 · {{s.confirmed?'已写入':s.stale?'依据已变，待重新确认':'待确认'}}</strong>
              <p v-if="s.prior_section" class="muted">原摘要　{{s.prior_section}}</p>
              <p>{{s.section}}</p>
              <div class="dd-actions"><button class="button" :disabled="disabled||!s.eligible" @click="act('确认风险摘要','confirm_section')">编辑并确认写入</button>
                <button v-if="s.confirmed" class="text-button" :disabled="disabled" @click="act('撤销写入','revoke_section')">撤销写入</button></div>
            </div>
          </template>
          <template v-else-if="kind==='checks'">
            <article v-for="c in rows" :key="c.id" class="dd-row">
              <strong>{{c.scope||'未选口径'}} · 财报 {{c.target||'待核'}}　{{amount(c.finance)}} 元</strong>
              <p>征信 {{c.source||'未披露'}}　{{amount(c.amount)}} 元　还原 {{amount(c.restored)}} 元　差额 {{amount(c.difference)}} 元</p>
              <p v-if="c.reason" class="dd-notice">{{c.reason}}</p>
              <div v-for="a in c.changes" :key="a.id" class="dd-card-title">
                {{a.date}} · {{a.category}} {{a.amount}} 元 · 本金 {{a.principal??'待拆分'}} {{a.manual?'（已补录）':''}}
                <button class="text-button" :disabled="disabled" @click="act('核实本金及费用 · '+a.amount+' 元','split_payment',{evidence_id:a.id})">核实拆分</button>
              </div>
            </article>
          </template>
          <template v-else-if="kind==='evidence'">
            <button v-if="evidence.length" class="text-button" @click="evidence=[]">查看全部依据</button>
            <article v-for="r in rows" :key="r.id" class="dd-row">
              <strong>{{r.locator}} {{r.edited?'· 已人工修订':''}}</strong>　<button class="text-button" @click="viewSource(r)">查看原页</button>
              <div class="dd-actions"><span v-for="(v,k) in r.fields" :key="k">{{k}}　{{v}}
                <button v-if="editable.includes(String(k))&&r.report_id===s.report_id&&!s.version_conflict" class="text-button" :disabled="disabled" @click="act('核实'+k,'correct_fact',{field:k,evidence_id:r.id})">纠正</button>
              </span></div>
            </article>
          </template>
          <div v-else-if="kind==='grid'&&rows.length" class="scroll">
            <table aria-label="近24个月账户履约">
              <thead><tr><th>账户</th><th v-for="cell in rows[0]?.cells" :key="cell.month">{{cell.month}}</th></tr></thead>
              <tbody><tr v-for="r in rows" :key="r.id">
                <th>{{r.account}}</th>
                <td v-for="cell in r.cells" :key="cell.month">
                  <button v-if="cell.evidence_ids.length" class="text-button" :class="{'field-error':/逾期|冲突/.test(cell.status)}" @click="original({...r,evidence_ids:cell.evidence_ids})">{{cell.status}}</button>
                  <span v-else class="muted">未披露</span>
                </td>
              </tr></tbody>
            </table>
          </div>
          <div v-else-if="rows.length" class="scroll">
            <table><thead><tr><th v-for="c in columns" :key="c">{{labels[c]}}</th><th>核验</th></tr></thead>
              <tbody><tr v-for="r in rows" :key="r.id"><td v-for="c in columns" :key="c">{{display(r,c)}}</td><td><button class="text-button" @click="original(r)">依据</button></td></tr></tbody>
            </table>
          </div>
          <p v-if="!loading&&!issue&&!total" class="muted">{{s.person&&kind==='checks'?'个人责任单独列示，不与企业财报直接比较。':'暂无可核实的对应明细。'}}</p>
          <div v-if="total>25" class="dd-actions"><button class="button" :disabled="page===1" @click="page--">上一页</button>第 {{page}} 页，共 {{total}} 条<button class="button" :disabled="page*25>=total" @click="page++">下一页</button></div>
        </template>
      </template>
      <CaseDialog v-if="preview && s.authorized" wide title="核对征信原页" @close="preview=undefined">
        <MaterialPreview :case-id="record.id" :material="preview.material" :locator="preview.locator"/>
      </CaseDialog>
      <CreditReview v-if="dialog" v-bind="dialog" :record="record" :s="s" :disabled="disabled" :save="save" @close="dialog=undefined"/>
    </template>
    <template v-else><h2>征信分析</h2><p>请上传企业或关联个人信用报告，并上传授权书或登记已核实的授权记录。</p><button class="text-button" @click="$emit('materials')">前往材料识别 →</button></template>
  </section>
</template>
<style scoped>
.credit{min-width:0;grid-template-columns:minmax(0,1fr);overflow-wrap:anywhere}
.credit button[aria-pressed=true]{color:var(--accent-ink);border-color:var(--accent);background:var(--selection)}
.metrics,.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(195px,100%),1fr));gap:14px;padding:16px}
.metrics{background:var(--selection);border-radius:10px}
.metrics button{text-align:left;font-size:13px;color:var(--muted)}
.metrics strong{display:block;font-size:22px;margin-top:8px;color:var(--accent-ink);font-variant-numeric:tabular-nums}
.facts{font-size:14px}
@container (max-width:500px){
  .facts{grid-template-columns:1fr;gap:8px;padding:6px}
  .facts span{display:flex;justify-content:space-between}
  .metrics{grid-template-columns:repeat(2,minmax(0,1fr));padding:12px;gap:8px}
  .metrics strong{font-size:17px}
  .metrics button{padding:3px}
}
.credit{container-type:inline-size}
.scroll{overflow:auto;max-width:100%}
table{border-collapse:collapse;width:100%;white-space:nowrap;font-size:14px}
th,td{text-align:left;padding:12px;border-bottom:1px solid var(--border)}
</style>
