export interface Version {
  id: string
  material_id: string
  issued: string
  as_of: string
  selected: boolean
  warnings: string[]
  processing?: { locator: string; provider: string; complete: boolean }[]
  balance?: string
  limit?: string
  institutions?: number
  change?: string
  rate?: string
}
export interface Check {
  scope: string
  target: string
  source: string
  amount: string | null
  finance?: string
  reason: string
  difference: string | null
  restored: string | null
  changes?: {id:string;date:string;amount:string;category:string;principal:string|null;manual:boolean}[]
}
export interface Subject {
  id: string
  name: string
  person: boolean
  roles: string[]
  reports: Version[]
  report_id?: string
  bound: boolean
  conflict: boolean
  version_conflict: boolean
  authorized: boolean
  external: boolean
  eligible: boolean
  expired?: boolean
  expiry_basis?: string
  basis_version?: string
  choices: string[]
  reason: string
  issued?: string
  as_of?: string
  warnings: string[]
  pending?: Record<string,number>
  metrics: Record<string,string|number|null|Record<string,string|number>>
  check?: Check
  confirmed: boolean
  stale: boolean
  section: string
  prior_section?: string
  evaluation?: {facts:string[];impact:string;questions:string;text: string; provider:string;refs:string[]}
}
export interface Summary {
  subjects: Subject[]
  policy: Record<string,number>
  slots: Record<string,string>
  risk_counts: Record<string,number>
  authorizations: {id:string;material_id:string;fields:Record<string,string>}[]
  notes: string[]
  sections: string[]
}
export type CreditPatch = { review_actions: [{ kind: string; subject_id:string; [field:string]: unknown }] }
export interface Row extends Partial<Check> {
  id:string
  label?:string
  report_id?:string
  severity?:'high'|'medium'|'info'
  opinion?:string
  state?:string
  basis_version?:string
  evidence_ids?:string[]
  locator?:string
  fields?:Record<string,string>
  edited?:boolean
  cells?: {month:string;status:string;evidence_ids:string[]}[]
  month?:string
  account?:string
  account_id?:string
  status?:string
}
