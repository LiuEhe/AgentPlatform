import { fieldLabel, type CaseView, type FieldEdit, type Material, type ReviewIssue } from './types'

interface MaterialGuide {
  title: string
  documents: string
  contents: string
  fields?: string[]
  typeId?: string
  types: string[]
  fileHint?: RegExp
}

const guides: Record<string, MaterialGuide> = {
  MISSING_BORROWER_IDENTITY: {
    title: '借款主体与经营资格',
    documents: '营业执照，或包含登记信息的企业概况与变更资料',
    contents: '企业登记全称、统一社会信用代码和经营范围。登记主体应与建档客户一致。',
    fields: ['申请人名称', '统一社会信用代码'],
    types: ['M03', 'M35'], fileHint: /营业执照|企业基本信息|公司简介/,
  },
  MISSING_GOVERNANCE: {
    title: '股权与实际控制人',
    documents: '公司章程，或包含股权信息的企业概况与变更资料',
    contents: '股东及持股或出资比例，并提供能明确实际控制人姓名的资料。资料齐全时可与主体证明共用。',
    fields: ['实际控制人'],
    types: ['M04', 'M35'], fileHint: /公司章程|企业章程|股东名册|股权结构/,
  },
  MISSING_REQUEST: {
    title: '本次授信申请方案',
    documents: '本次授信申请书',
    contents: '申请企业、申请金额及单位、资金用途、申请期限和申请利率。金额应与建档信息一致。',
    fields: ['申请授信额度', '授信用途_借款人申请', '期限_借款人申请', '利率_借款人申请'],
    typeId: 'M31',
    types: ['M31'], fileHint: /(?:借款|贷款|授信)申请|调查报告/,
  },
  MISSING_CONTROLLER: {
    title: '实际控制人身份证明',
    documents: '实际控制人的清晰身份证原件图',
    contents: '能读出姓名和证件号码，并能与企业材料中的实际控制人对应。',
    fields: ['身份证号'],
    typeId: 'M05',
    types: ['M05'], fileHint: /身份证/,
  },
  MISSING_CREDIT: {
    title: '征信及负债风险',
    documents: '借款企业征信报告',
    contents: '企业主体、报告日期，以及实际征信结论、账户状态或逾期记录。查询授权书用于证明授权。',
    fields: ['借款人征信情况及不良记录'],
    typeId: 'M21',
    types: ['M21'], fileHint: /^(?!.*授权).*征信报告/,
  },
  MISSING_LITIGATION: {
    title: '司法及公共风险查询',
    documents: '司法查询结果，或相关诉讼、仲裁及执行文书',
    contents: '查询结果应包含主体、日期、查询范围及明确结果。案件文书应包含当事人、案号、文书日期及裁判结果或执行状态。',
    fields: ['借款人涉诉情况'],
    types: ['M49', 'M61'], fileHint: /司法查询|涉诉查询|判决书|执行裁定书/,
  },
  MISSING_FINANCIAL: {
    title: '财务或经营材料',
    documents: '财务报表，或至少两类经营材料（如销售台账和开票明细）',
    contents: '写明企业、报表或统计期间、金额和单位。用于交叉验证的经营材料应能对应同一企业与期间。',
    types: ['M39', 'M01', 'M11', 'M12', 'M16', 'M17', 'M18', 'M19', 'M20', 'M26', 'M36', 'M38', 'M67', 'M68', 'M69'],
    fileHint: /财务报表|资产负债表|利润表|经营合同|购销合同|水电费|用电|用水|经营发票|销售台账|银行流水/,
  },
  MISSING_PREMISES: {
    title: '经营场所依据', documents: '经营场所租赁合同或权属证明', contents: '包含租赁或产权主体、场所地址及对应使用信息。',
    types: ['M07', 'M06', 'M27'],
  },
  MISSING_FAMILY: {
    title: '家庭与婚姻信息', documents: '户口簿或结婚证', contents: '包含与担保或共同财产相关人员及可核验的关系。',
    types: ['M08', 'M09'],
  },
  MISSING_GUARANTEE: {
    title: '担保与抵押依据', documents: '对应担保、抵押、质押文件或权属证明', contents: '包含主体、担保方式、金额或标的及相关期限。',
    types: ['M23', 'M27', 'M29', 'M30', 'M44', 'M45', 'M46', 'M59'],
  },
  MISSING_ONSITE: {
    title: '现场调查记录', documents: '现场调查照片、走访或访谈记录', contents: '包含调查对象、日期、地点与核实事项。',
    types: ['M51', 'M52'],
  },
}
const fieldGroups = new Map(Object.entries(guides).flatMap(([code, guide]) =>
  (guide.fields ?? []).map(field => [field, code] as const)))

export function materialRelation(item: ReviewItem, material: Material) {
  if (item.issues.some(issue => issue.material_id === material.id)) return 'cited'
  const guide = item.guide
  if (!guide) return
  if (material.type_id && guide.types.includes(material.type_id)) return 'classified'
  if (guide.fileHint?.test(material.file_name)) return 'suggested'
}

export interface ReviewItem {
  key: string
  title: string
  issues: ReviewIssue[]
  fields: string[]
  field?: string
  guide?: MaterialGuide
  group?: string
  state: 'pending' | 'confirmed' | 'missing' | 'blank'
  conflict?: boolean
  hasEvidence?: boolean
}

const backgroundIssues = new Set(['MATERIAL_INCOMPLETE', 'MATERIAL_UNVERIFIED', 'SUBJECT_UNVERIFIED', 'PARTIAL_MATERIAL', 'OCR_REVIEW_REQUIRED'])
const draftIssues: Record<string, { title: string; message: string }> = {
  SUBJECT_MISMATCH: { title: '草稿主体不一致', message: '现有证据中的主体不一致。请对照建档企业名称和相关原件，确认报告引用的主体。' },
  CREDIT_RISK: { title: '授信风险事项', message: '相关证据提到逾期、失信或执行等信息。请在草稿中核对风险结论。' },
}

export function evidenceForField(record: CaseView, field: string) {
  const ids = new Set(record.fields[field]?.evidence_ids)
  const sources = record.evidence.filter(item => item.reviewable)
  const cited = sources.filter(item => ids.has(item.evidence_id))
  const baseField = field.replace(/（(?:本期|上期|上两期)）$/, '')
  const periods = new Set(cited.map(item => item.period).filter(Boolean))
  return [...cited, ...sources.filter(item => !ids.has(item.evidence_id) &&
    item.field_key === baseField && !item.mixed_subjects && (!periods.size || periods.has(item.period)))]
}

export function confirmableFieldEdit(record: CaseView, key: string): FieldEdit | undefined {
  const field = record.fields[key]
  if (!field || field.confirmed || field.source === 'conflict' || !field.value.trim() ||
    !field.evidence_ids.length || record.issues.some(issue => issue.field_key === key && issue.code === 'FIELD_CONFLICT')) return
  const sources = new Map(evidenceForField(record, key).map(item => [item.evidence_id, item]))
  if (!field.evidence_ids.every(id => {
    const source = sources.get(id)
    return source && source.value === field.value && !source.mixed_subjects
  })) return
  return { field_key: key, value: field.value, evidence_ids: field.evidence_ids }
}

export function reviewChecklist(record: CaseView) {
  const gaps = new Map<string, ReviewItem>()
  const fields = new Map(Object.entries(record.fields).map(([key, candidate]): [string, ReviewItem] => [key, {
    key: 'field:' + key, title: fieldLabel(key), field: key, issues: [], fields: [],
    state: candidate.confirmed ? 'confirmed' : 'pending', conflict: candidate.source === 'conflict',
    hasEvidence: evidenceForField(record, key).length > 0,
  }]))

  function needMaterial(code: string, issue: ReviewIssue) {
    let item = gaps.get(code)
    if (!item) {
      const guide = guides[code]
      item = { key: code, group: code, title: guide?.title ?? issue.label ?? issue.message, guide, issues: [], fields: [], state: 'missing' }
      gaps.set(code, item)
    }
    item.issues.push(issue)
    if (issue.field_key && !item.fields.includes(issue.field_key)) item.fields.push(issue.field_key)
  }
  for (const issue of record.issues) {
    if (issue.blocking === false) continue
    if (backgroundIssues.has(issue.code)) continue
    const key = issue.field_key
    const field = key ? fields.get(key) : undefined
    if (issue.code.startsWith('MISSING_')) {
      needMaterial(issue.code, issue)
    } else if (field) {
      field.issues.push(issue)
      if (issue.code === 'FIELD_CONFLICT') field.conflict = true
    } else if (key) {
      needMaterial(fieldGroups.get(key) ?? 'field:' + key, { ...issue, label: fieldLabel(key) })
    } else {
      const draft = draftIssues[issue.code]
      needMaterial(issue.code, draft ? { ...issue, label: draft.title, message: draft.message } : issue)
    }
  }
  const items = [...fields.values()]
  const blank = (record.manual_field_keys ?? []).filter(key => !fields.has(key)).map((key): ReviewItem => ({
    key: 'field:' + key, title: fieldLabel(key), field: key, fields: [],
    issues: record.issues.filter(issue => issue.field_key === key), state: 'blank',
  }))
  return { pending: items.filter(item => item.state === 'pending'), missing: [...gaps.values()],
    confirmed: items.filter(item => item.state === 'confirmed'), blank }
}
