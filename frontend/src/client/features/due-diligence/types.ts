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
export const phases = { collecting: '材料收集', processing: '处理中', review: '待审稿', generated: '已生成', archived: '只读归档' }
export const statuses: Record<string, string> = {
  pending: '待处理', processing: '处理中', review: '待复核', needs_review: '待复核', complete: '完成', failed: '失败', excluded: '排除',
}
export interface Intake {
  company_name: string
  amount_wan: string
  loan_type: string
}
export interface Material {
  id: string
  file_name: string
  suffix: 'docx' | 'jpg' | 'pdf' | 'xlsx'
  size_bytes: number
  sha256: string
  type_id: string | null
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
  value?: string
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
  reason: string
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
export interface CaseView extends Intake {
  id: string
  phase: keyof typeof phases
  revision: number
  material_types?: Record<string,string>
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
