import type { FileView } from '../conversation-assistant/types'

export const loans = ['流动资金贷款'] as const
export const materialAccept = '.docx,.jpg,.pdf,.xlsx'
export const materialLimits = '支持 DOCX、JPG、PDF、XLSX。单件上限 32 MiB，每案最多 64 件，合计 128 MiB。'
export function materialError(file: File) {
  if (!materialAccept.split(',').some(suffix => file.name.toLowerCase().endsWith(suffix)))
    return '只支持 DOCX、XLSX、PDF 和 JPG。'
  if (!file.size || file.size > 32 * 1024 ** 2) return '请选择非空原件，单件上限 32 MiB。'
  return ''
}
export const phases = { collecting: '材料收集', processing: '处理中', review: '草稿审阅', generated: '已生成', archived: '只读归档' }
export const statuses: Record<string, string> = {
  pending: '待识别', processing: '识别中', review: '已尝试识别', complete: '已读取', failed: '识别失败',
}
export interface Intake {
  company_name: string
  amount_wan: string
  loan_type: string
}
export const methods = { local: '本地解析', ocr: '本地 OCR', text: '模型文本提取', vision: '模型视觉提取' }
export interface Material {
  methods?: Partial<Record<keyof typeof methods, number>>
  unreadable?: number
  extracted?: number
  id: string
  file_name: string
  suffix: 'docx' | 'jpg' | 'pdf' | 'xlsx'
  size_bytes: number
  sha256: string
  type_id: string | null
  type_manual: boolean
  included: boolean
  status: string
  error: string | null
  has_recognized_text?: boolean
}
export interface Evidence {
  evidence_id: string
  field_key?: string | null
  source_field?: string
  mixed_subjects?: boolean
  material_id: string
  file_name: string
  locator: string
  text: string
  reviewable: boolean
  value?: string
  period?: string
}
export interface ReviewField {
  value: string
  source: string
  evidence_ids: string[]
  confirmed: boolean
}
export interface FieldEdit {
  field_key: string
  value: string
  evidence_ids: string[]
}
export interface ReviewIssue {
  code: string
  message: string
  blocking: boolean
  field_key?: string
  material_id?: string
  label?: string
}
export const fieldLabel = (key: string) => key === '申请授信额度' ? '申请金额' : key.replace('_借款人申请', '')
export type ReportKind = 'draft' | 'formal'
export const variants = { business: '业务版 Word', provenance: '溯源版 Word', evidence: '证据清单', bundle: '证据包' }
export type Variant = keyof typeof variants
export interface Report { version: number; kind: ReportKind; created_at: string }
export interface MockCreditLookup {
  source: 'mock'
  subject_name: string
  report_date: string
  ownership: {
    actual_controller: string
    shareholders: { name: string; share_percent: string }[]
  }
  accounts: {
    institution: string
    kind: string
    status: '正常' | '逾期'
    balance_yuan: string
    overdue_yuan: string
  }[]
}
export interface Reading { label: string; period: string; value: string | null; unit: string }
export interface Metric extends Reading { id: string; formula: string; reason: string; inputs: Reading[]; evidence_ids: string[] }
export interface Question { material_id?: string; key: string; title: string; reason: string; action: string; status: string; text: string; evidence_ids: string[] }
export interface Chapter { key: string; base: string; text: string; confirmed: boolean; evidence_ids: string[] }
export type DetailKind = 'transactions' | 'invoices'
export interface Detail { id: string; file_name: string; material_id: string; locator: string; date: string; amount: string; number: string; other: string; account?: string; balance?: string; tax?: string; memo?: string; category: string; suggestion?: string; basis?: string; excluded?: string }
export interface AnalysisEdit { kind: 'question' | 'transaction' | 'chapter'; key: string; text: string; confirmed?: boolean; status?: string }
export interface Analysis {
  fingerprint: string
  metrics: Metric[]
  monthly: { period: string; account: string; income: string; expense: string; balance: string }[]
  parties: { period: string; other: string; amount: string; label: string; share: string | null }[]
  questions: Question[]
  chapters: Chapter[]
  counts: Record<DetailKind, number>
  model_error?: boolean
}
export interface CaseView extends Intake {
  analysis?: Analysis | null
  id: string
  phase: keyof typeof phases
  revision: number
  material_types?: Record<string,string>
  selectable_material_types?: string[]
  manual_field_keys?: string[]
  credit_lookup?: MockCreditLookup
  materials: Material[]
  fields: Record<string, ReviewField>
  evidence: Evidence[]
  issues: ReviewIssue[]
  has_assessment: boolean
  active_run_id: string | null
  reports: Report[]
  draft_ready: boolean
  formal_ready: boolean
  archived_messages?: { message_id: string; role: string; content: string; created_at: string }[]
  archived_files?: FileView[]
}
export interface Preview { material_id: string; status: string; blocks: { locator: string; text: string }[]; error: string | null }
export interface FailedUpload { file: File; replaces?: string; typeId?: string; message: string }
export const errorMessage = (reason: unknown) => reason instanceof Error ? reason.message : '操作失败，请重试。'
