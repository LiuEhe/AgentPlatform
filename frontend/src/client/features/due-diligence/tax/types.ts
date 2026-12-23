export interface Selection {
  subject_ids: string[]
  tax_kinds: string[]
  year: number
  date_basis: 'treasury' | 'period'
  amount_basis: 'net' | 'gross'
}
interface Totals { gross: string; refund: string; net: string }
export interface TaxSummary extends Totals {
  selection: Selection
  kinds: string[]
  years: number[]
  subjects: { id: string; name: string; tax_id: string; uncertain: boolean }[]
  applicant: string | null
  selected_names: string[]
  amount: string | null
  missing: string[]
  warnings: string[]
  by_kind: (Totals & { kind: string })[]
  by_subject: (Totals & { id: string })[]
  version: string
  label: string
  confirmed: boolean
  adopted: boolean
  invalid_scope?: boolean
  manual_stale?: boolean
  stale: boolean
  text: string
  model_error: boolean
  status: 'complete' | 'review' | 'empty'
}
export interface TaxPatch {
  review_actions: [{ op: 'tax.select' | 'tax.confirm_partial'; field: '上年纳税额'; selection: Selection; version: string }]
}
interface Source {
  subject_id: string
  period: string
  evidence_ids: string[]
  label: string
  value: string
}
export interface TaxPage {
  revision: number
  page: number
  size: number
  total: number
  summary: TaxSummary
  sources: Record<string, string>
  indicators: (Source & { start: string; end: string; unit: string })[]
  items: (Source & {
    id: string; name: string; form: string; basis: string; kind: string; item: string; raw: string
    number: string; booked: string; filed: string; corrected: boolean; amount: string; unit: string
    excluded?: string; included?: boolean; file_name: string; locator: string; text: string
    other: string; other_value: string | null; difference: string | null; rate: string | null; reason: string
  })[]
}
export const money = (s?: string | null) => s == null ? '—' : s.replace(/\B(?=(\d{3})+\.)/g, ',')
