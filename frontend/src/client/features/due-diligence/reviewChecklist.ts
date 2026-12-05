import { fieldLabel, type CaseView, type Material, type ReviewIssue } from './types'

interface MaterialGuide {
  title: string
  documents: string
  contents: string
  fields?: string[]
  typeId?: string
}

const guides: Record<string, MaterialGuide> = {
  MISSING_BORROWER_IDENTITY: {
    title: '借款主体与经营资格',
    documents: '营业执照，或包含登记信息的企业概况与变更资料',
    contents: '企业登记全称、统一社会信用代码和经营范围。登记主体应与建档客户一致。',
    fields: ['申请人名称', '统一社会信用代码'],
  },
  MISSING_GOVERNANCE: {
    title: '股权与实际控制人',
    documents: '公司章程，或包含股权信息的企业概况与变更资料',
    contents: '股东及持股或出资比例，并提供能明确实际控制人姓名的资料。资料齐全时可与主体证明共用。',
  },
  MISSING_REQUEST: {
    title: '本次授信申请方案',
    documents: '本次授信申请书',
    contents: '申请企业、申请金额及单位、资金用途、申请期限和申请利率。金额应与建档信息一致。',
    fields: ['申请授信额度', '授信用途_借款人申请', '期限_借款人申请', '利率_借款人申请'],
    typeId: 'M31',
  },
  MISSING_CONTROLLER: {
    title: '实际控制人身份证明',
    documents: '实际控制人的清晰身份证原件图',
    contents: '能读出姓名和证件号码，并能与企业材料中的实际控制人对应。已上传时先检查原图、分类和人员归属。',
    typeId: 'M05',
  },
  MISSING_CREDIT: {
    title: '征信及负债风险',
    documents: '借款企业征信报告',
    contents: '企业主体、报告日期，以及实际征信结论、账户状态或逾期记录。查询授权书用于证明授权。',
    fields: ['借款人征信情况及不良记录'],
    typeId: 'M21',
  },
  MISSING_LITIGATION: {
    title: '司法及公共风险查询',
    documents: '司法查询结果，或相关诉讼、仲裁及执行文书',
    contents: '查询结果应包含主体、日期、查询范围及明确结果。案件文书应包含当事人、案号、文书日期及裁判结果或执行状态。',
    fields: ['借款人涉诉情况'],
  },
  MISSING_FINANCIAL: {
    title: '财务或经营材料',
    documents: '财务报表，或至少两类经营材料（如销售台账和开票明细）',
    contents: '写明企业、报表或统计期间、金额和单位。用于交叉验证的经营材料应能对应同一企业与期间。',
  },
  MISSING_PREMISES: {
    title: '经营场所依据', documents: '经营场所租赁合同或权属证明', contents: '包含租赁或产权主体、场所地址及对应使用信息。',
  },
  MISSING_FAMILY: {
    title: '家庭与婚姻信息', documents: '户口簿或结婚证', contents: '包含与担保或共同财产相关人员及可核验的关系。',
  },
  MISSING_GUARANTEE: {
    title: '担保与抵押依据', documents: '对应担保、抵押、质押文件或权属证明', contents: '包含主体、担保方式、金额或标的及相关期限。',
  },
  MISSING_ONSITE: {
    title: '现场调查记录', documents: '现场调查照片、走访或访谈记录', contents: '包含调查对象、日期、地点与核实事项。',
  },
}
const fieldGroups = new Map(Object.entries(guides).flatMap(([code, guide]) =>
  (guide.fields ?? []).map(field => [field, code] as const)))

export interface ReviewItem {
  key: string
  title: string
  issues: ReviewIssue[]
  fields: string[]
  material?: Material
  field?: string
  guide?: MaterialGuide
  group?: string
}

export function reviewChecklist(record: CaseView) {
  const uploaded: ReviewItem[] = record.materials.filter(material => material.included).map(material => ({
    key: 'material:' + material.id, title: material.file_name, issues: [], fields: [], material,
  }))
  const byMaterial = new Map(uploaded.map(item => [item.material?.id, item]))
  const gaps = new Map<string, ReviewItem>()
  const fields = new Map<string, ReviewItem>()
  const other = new Map<string, ReviewItem>()
  const evidenceIds = new Set(record.evidence.map(item => item.evidence_id))
  const evidenceFields = new Set(record.evidence.map(item => item.field_key))

  function needMaterial(code: string, issue: ReviewIssue) {
    let item = gaps.get(code)
    if (!item) {
      const guide = guides[code]
      item = { key: code, group: code, title: guide?.title ?? issue.label ?? issue.message, guide, issues: [], fields: [] }
      gaps.set(code, item)
    }
    item.issues.push(issue)
    if (issue.field_key && !item.fields.includes(issue.field_key)) item.fields.push(issue.field_key)
  }
  for (const issue of record.issues) {
    if (issue.code.startsWith('MISSING_')) {
      needMaterial(issue.code, issue)
      continue
    }
    const material = issue.material_id ? byMaterial.get(issue.material_id) : undefined
    const key = issue.field_key
    const candidate = key && record.fields[key]
    if (key && candidate && (candidate.evidence_ids.some(id => evidenceIds.has(id)) || evidenceFields.has(key))) {
      const entry = fields.get(key) ?? { key: 'field:' + key, title: fieldLabel(key), field: key, issues: [], fields: [] }
      entry.issues.push(issue)
      fields.set(key, entry)
    } else if (material) {
      material.issues.push(issue)
    } else if (key) {
      const group = fieldGroups.get(key)
      if (group) needMaterial(group, issue)
      else needMaterial('field:' + key, { ...issue, label: fieldLabel(key) })
    } else {
      const entry = other.get(issue.code) ?? { key: issue.code, title: issue.label ?? issue.message, issues: [], fields: [] }
      entry.issues.push(issue)
      other.set(issue.code, entry)
    }
  }
  return { uploaded, missing: [...gaps.values()], fields: [...fields.values()], other: [...other.values()] }
}
