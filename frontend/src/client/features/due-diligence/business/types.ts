export const ranking = { invoice: '不含税净开票额', transaction: '已核实经营收付', contract: '含税合同额' }
type Basis = keyof typeof ranking
export interface Business {
  totals: Record<string, string>
  contract_count: number
  invoice_count: number
  source_count: number
  matched: number
  unassigned: number
  invalid: number
  net_only: number
  stale: string[]
  products: string[]
  warnings: string[]
  warning_count: number
  check_count: number
  basis: Basis
  year: string
  years: string[]
  leaders: Record<string, { other: string; amount: string; months: string[]; products: string[] }[]>
}
export interface Evidence { id: string; file_name: string; material_id: string; locator: string }
interface Part { contract_id: string; number: string; amount_yuan: string }
interface Fact {
  id: string
  number: string
  direction: string
  other: string
  product?: string
  date: string
  refs: Evidence[]
  basis: string
}
export interface Contract extends Fact {
  issue: string
  total: string
  signed?: string
  terms?: string
  due?: string
  validity?: string
  fulfilment: string
  warnings: string[]
  invoiced: string | null
  paid: string
  invoiced_pct: string | null
  paid_pct: string | null
  difference: string | null
  links: (Part & { source_id: string; source_kind: string; method: string; reason: string })[]
}
interface Invoice extends Fact {
  excluded?: string
  gross: string
  face_gross: string
  lines: { line_no: string; product: string; units: string; price: string; amount: string; tax: string }[]
  face_amount: string
  tax: string
  amount: string
  contract?: string
  original?: string
}
export interface Source extends Fact {
  source_kind: 'transaction' | 'invoice'
  version: string
  memo?: string
  available: string
  remaining: string
  method: string
  reason: string
  allocations: Part[]
  candidates: string[]
}
interface Check {
  period: string; label: string; value: string; other: string
  other_value: string | null; difference: string | null; reason: string
}
export interface Rows {
  contracts: Contract
  allocations: Source
  invoices: Invoice
  invalid: { source_id: string; number: string; other: string; reason: string; revision: number; allocations: Part[] }
  cross_checks: Check
}
export type BusinessPatch = { review_actions: [
  { op: 'business.rank'; basis: Basis; year: string }
  | { op: 'business.allocate'; source_id: string; source_kind: Source['source_kind']; source_version: string; reason: string; allocations: Pick<Part, 'contract_id' | 'amount_yuan'>[] }
] }
