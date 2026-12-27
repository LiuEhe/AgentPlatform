export const loans = ['流动资金贷款'] as const
export const imageAccept = '.jpg,.jpeg,.png'
export const materialAccept = `.docx,${imageAccept},.pdf,.xlsx`
export const isMaterialImage = (suffix: string) => imageAccept.split(',').includes('.' + suffix.toLowerCase())
export const materialLimits = '支持 DOCX、JPG、JPEG、PNG、PDF、XLSX。单件上限 32 MiB，每案最多 64 件，合计 128 MiB。'
export function materialError(file: File) {
  if (!materialAccept.split(',').some(suffix => file.name.toLowerCase().endsWith(suffix)))
    return '只支持 DOCX、XLSX、PDF、JPG、JPEG 和 PNG。'
  if (!file.size || file.size > 32 * 1024 ** 2) return '请选择非空原件，单件上限 32 MiB。'
  return ''
}
export const phases = { collecting: '材料收集', processing: '处理中', review: '草稿复核' }
export const statuses: Record<string, string> = {
  pending: '待识别', processing: '识别中', review: '已尝试识别', complete: '已读取', failed: '识别失败',
}
export interface Intake {
  company_name: string
  customer_manager: string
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
  suffix: 'docx' | 'jpg' | 'jpeg' | 'png' | 'pdf' | 'xlsx'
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
export interface ReviewIssue {
  code: string
  message: string
  blocking: boolean
  field_key?: string
  material_id?: string
  label?: string
}
export const fieldLabel = (key: string) => key === '申请授信额度' ? '申请金额' : key.replace('_借款人申请', '')
export type Part = { text: string } | { key: string; kind: 'text' | 'check' | 'photo' }
export interface BankTable {
  columns: number[]
  rows: { width: number; height: number; blocks: Block[] }[][]
}
export type Block = { parts: Part[] } | { table: BankTable }
export type Changes = Record<string, string | null>
export type ReviewPatch = import('./review/types').ReviewActionPatch | import('./credit-report/types').CreditPatch | import('./finance/types').FinancePatch | import('./tax/types').TaxPatch | import('./bank-flow/types').BankPatch | import('./business/types').BusinessPatch
export type SaveReview = (payload: ReviewPatch) => Promise<boolean>

export interface CaseView extends Intake {
  modules: { basic_diligence?: import('./review/types').BasicSummary; cross_validation?: import('./review/types').ValidationSummary; credit_report?: import('./credit-report/types').Summary; finance: import('./finance/types').Finance; tax?: import('./tax/types').TaxSummary; bank_flow?: import('./bank-flow/types').Flow; business?: import('./business/types').Business }
  layout: { cover: Part[][]; table: BankTable }
  draft: {
    supplements?: string[]
    needs_scope: string[]
    values: Record<string, string>
    manual: Record<string, string>
    automatic: Record<string, string>
    origins: Record<string, string>
    conflicts: Record<string, string[]>
    stale: Record<string, string>
    references: Record<string, string[]>
    model_error: boolean
  }
  id: string
  phase: keyof typeof phases
  revision: number
  material_types?: Record<string,string>
  selectable_material_types?: string[]
  materials: Material[]
  evidence: Evidence[]
  issues: ReviewIssue[]
  has_assessment: boolean
  active_run_id: string | null
}
export interface Preview { material_id: string; status: string; blocks: { locator: string; text: string }[]; error: string | null }
export interface FailedUpload { file: File; replaces?: string; typeId?: string; message: string }
export const errorMessage = (reason: unknown) => reason instanceof Error ? reason.message : '操作失败，请重试。'
