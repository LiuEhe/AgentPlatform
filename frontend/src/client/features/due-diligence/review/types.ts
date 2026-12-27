export interface Review {
  id: string
  version: string
  review: string
  reason: string
}
export interface Fact extends Review {
  group: string
  label: string
  key: string
  value: string
  selected?: string
  options: { id: string; value: string; file: string; locator: string }[]
  approval: boolean
  conflict: boolean
}
export interface Reference { id: string; material_id: string; file: string; locator: string; text: string; eligible?: boolean }
export interface Shareholder {
  fact: Fact; file: string; ids: string[]; 股东名称: string; 出资比例?: string; 认缴出资额?: string; 实缴出资额?: string; 出资期限?: string
}
export interface BasicSummary {
  fields: Fact[]
  totals: { material_id: string; file: string; ratio?: string; capital?: string }[]
  count: number
  conflicts: number
  missing: string[]
  warnings: string[]
  evaluation?: string
}
export interface Check extends Review {
  code: string
  title: string
  period: string
  status: string
  sources: { label: string; value: string | null; unit: string }[]
  advice: string
  reason_hint: string
  difference: string | null
  rate: string | null
  formula: string
  alignable: boolean
}
export interface ValidationSummary {
  overview: { rule_count: number; total: number; counts: Record<string,number>; periods: string[] }
  categories: Record<string,string>
  review_summary: Record<string,number>
  warnings: string[]
  missing: string[]
  evaluation?: string
}
export interface Rows {
  basic_shareholders: Shareholder
  basic_identities: Fact
  basic_judicial: Fact
  basic_evidence: Reference
  validation_items: Check
  validation_evidence: Reference
}
export type Op = 'basic.confirm_field' | 'basic.bind_role' | 'basic.correct_field' | 'basic.review_judicial' | 'basic.reset'
 | 'validation.confirm' | 'validation.request_material' | 'validation.not_applicable' | 'validation.reopen'
export type ReviewActionPatch = { review_actions: [{
  op: Op; id: string; version: string; evidence_id?: string; reason: string; value?: string; aligned?: boolean
}] }
