export interface Cell {
  statement: string
  period: string
  label: string
  value: string
  automatic: string
  origin: string
  evidence_ids: string[]
}
interface Metric {
  id: string
  label: string
  period: string
  module: string
  value: string | null
  unit: string
  formula: string
  inputs: { label: string; period: string; value: string; unit: string }[]
  reason: string
  evidence_ids: string[]
}
interface Scope {
  periods: string[]
  cells: Cell[]
  metrics: Metric[]
  modules: { name: string; summary: string; text: string; stale: boolean }[]
  risks: { period: string; message: string; labels: string[]; affected: string[]; action: string; evidence_ids: string[] }[]
  missing: string[]
  warnings: string[]
  disclosures: string[]
  model_error: boolean
}
export interface Finance {
  status: string
  report_scope: string | null
  scopes: Record<string, Scope>
  unassigned: string[]
  unbound_edits?: Record<string, string>
  warnings: string[]
  missing: string[]
}
export interface FinancePatch {
  report_scope?: string
  finance_edits?: (Pick<Cell, 'period' | 'label' | 'statement'> & {
    scope: string
    operation: 'set' | 'clear' | 'reset'
    value?: string
  })[]
}
export type SaveFinance = (patch: FinancePatch) => Promise<boolean>
export function scopeName(key: string, names: string[]) {
  return key.startsWith('未标明:') ? '待核实 · 文件 ' + (names.indexOf(key) + 1) : key
}
