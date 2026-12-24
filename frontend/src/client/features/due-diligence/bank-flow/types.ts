export interface Totals {
  count: number
  pending: number
  raw_in: string
  raw_out: string
  income: string
  expense: string
  net: string
}
export interface Account extends Totals {
  id: string
  role: 'personal' | 'corporate' | 'unverified'
  owner: string
  masked: string
  bank: string
  start: string
  end: string
  selected: boolean
  own: boolean
  relationship: string
  complete_months: string[]
  sources: string[]
  warnings: string[]
  blocked: number
  avg_in: string | null
  avg_out: string | null
  daily_average: string | null
}
type Basis = 'receipts' | 'inflow' | 'both' | null
export interface Flow extends Totals {
  accounts: Account[]
  anchor: string
  window: string[]
  flow_basis: Basis
  monthly: (Totals & { period: string })[]
  leaders: { direction: string; unknown: string; top_share: string | null; rows: { other: string; amount: string; share: string | null }[] }[]
  corporate_share: string | null
  report: Record<string, string>
  warnings: string[]
  warning_count: number
  risks: { id: string; message: string; account_id: string; source: string }[]
  risk_count: number
  stale: string[]
}
export const states = { pending: '待确认', included: '已纳入', excluded: '已排除', linked: '已关联', blocked: '已隔离', outside: '范围外' }
export interface Transaction {
  id: string
  account_id: string
  material_id: string
  file_name: string
  locator: string
  date: string
  clock?: string
  amount: string
  balance: string
  effective?: string
  allocated?: string
  other: string
  other_account: string
  memo: string
  number: string
  suggested: string
  category: string
  suggestion?: string
  basis?: string
  excluded?: string
  reason: string
  manual: boolean
  review_state: keyof typeof states
  linked_ids: string[]
  balance_error?: boolean
  link_kind?: string
}
export interface TransactionPage { page: number; size: number; total: number; revision: number; items: Transaction[] }
export type BankPatch = { review_actions: [
  { op: 'bank_flow.select_accounts'; account_ids: string[]; personal: Record<string,string>; own_ids: string[]; flow_basis: Basis }
  | { op: 'bank_flow.classify'; mode: 'include' | 'exclude' | 'reset'; transaction_ids: string[]; reason: string; category?: string }
  | { op: 'bank_flow.link'; kind: 'transfer' | 'refund' | 'reset'; source: string; target: string; reason: string }
] }
export function money(value?: string | null) {
  if (!value) return '—'
  const [whole, fraction] = value.split('.')
  return whole!.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + (fraction || '').padEnd(2, '0')
}
export const role = { personal: '个人经营待核实', corporate: '企业对公', unverified: '归属待核实' }
export const name = (a: Account) => [a.owner, a.bank, a.masked].filter(Boolean).join(' · ')
