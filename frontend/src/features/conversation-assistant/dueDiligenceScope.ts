import type { FileView } from './types'

export const dueDiligenceFileLimit = 8

export const diligenceTimezones = [
  { value: 'Asia/Shanghai', label: '上海' }, { value: 'UTC', label: 'UTC' },
  { value: 'Europe/London', label: '伦敦' }, { value: 'America/New_York', label: '纽约' },
] as const

export interface DueDiligenceScope {
  entity: string
  jurisdiction: string
  asOf: string
  timezone: typeof diligenceTimezones[number]['value'] | ''
  purpose: string
  category: '公开' | '合成' | '公开及合成' | ''
  identifier?: string
  availableDates?: Record<string, string>
}

export const blankDiligenceScope: DueDiligenceScope = {
  entity: '', jurisdiction: '', asOf: '', timezone: 'Asia/Shanghai', purpose: '', category: '公开',
}

export const blankSupplementScope: DueDiligenceScope = { ...blankDiligenceScope, timezone: '', category: '' }

export const exampleDiligenceScope: DueDiligenceScope = {
  entity: '远岚生物科技有限公司', jurisdiction: '中国大陆 · 上海市', asOf: '2025-06-30',
  timezone: 'Asia/Shanghai', purpose: '核对经营和财务披露，记录待复核事项。', category: '合成',
}

const scopeFields = {
  entity: '企业法定名称', jurisdiction: '注册辖区', asOf: '调查截止日',
  timezone: '时区', purpose: '调查目的', category: '材料类别', identifier: '企业标识',
} as const
const scopeKeys = Object.keys(scopeFields) as (keyof typeof scopeFields)[]

export function formatDiligenceRequest(scope: DueDiligenceScope, files: FileView[] = [], supplement = false) {
  const lines = [supplement ? '补充尽调。' : '发起尽调。']
  for (const key of scopeKeys) {
    const value = scope[key]?.trim().replace(/\s+/g, ' ')
    if (value || (!supplement && key !== 'identifier')) lines.push(`${scopeFields[key]}：${value ?? ''}`)
  }
  for (const file of files) {
    const date = scope.availableDates?.[file.file_id]?.trim()
    if (date) lines.push(`材料可用日期：${file.original_name}：${date}`)
  }
  return lines.join('\n')
}

export function readDiligenceRequest(content: string, files: FileView[], previous?: DueDiligenceScope | null) {
  const [command, ...lines] = content.split('\n')
  if (command !== '发起尽调。' && command !== '补充尽调。') return undefined
  const scope = { ...blankSupplementScope, ...previous, availableDates: { ...previous?.availableDates } }
  for (const key of scopeKeys) {
    const prefix = `${scopeFields[key]}：`
    const value = lines.find(line => line.startsWith(prefix))?.slice(prefix.length)
    if (value === undefined) continue
    if (key === 'timezone') {
      const zone = diligenceTimezones.find(zone => zone.value === value)
      if (zone) scope.timezone = zone.value
    } else if (key === 'category') {
      if (value === '公开' || value === '合成' || value === '公开及合成') scope.category = value
    } else {
      scope[key] = value
    }
  }
  const dateLines = lines.map(line => line.replace(/^材料可用日期：/, ''))
  for (const file of files) {
    const prefix = `${file.original_name}：`
    const value = dateLines.find(line => line.startsWith(prefix))?.slice(prefix.length)
    if (value && validDiligenceDate(value)) scope.availableDates[file.file_id] = value
  }
  return { scope, supplement: command === '补充尽调。' }
}

export function validDiligenceDate(value: string) {
  const trimmed = value.trim()
  const date = new Date(`${trimmed}T00:00:00Z`)
  return /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(trimmed) && !trimmed.startsWith('0000') &&
    Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === trimmed
}

export function diligenceFieldErrors(scope: DueDiligenceScope, supplement = false) {
  const entity = scope.entity.trim()
  return {
    entity: !entity ? (supplement ? '' : '请输入企业法定名称。') :
      /[\p{L}\p{N}]/u.test(scope.entity) ? '' : '企业法定名称需包含文字或数字。',
    jurisdiction: supplement || scope.jurisdiction.trim() ? '' : '请输入注册辖区。',
    asOf: (supplement && !scope.asOf.trim()) || validDiligenceDate(scope.asOf) ? '' : '请输入有效的调查截止日，格式为 YYYY-MM-DD。',
    purpose: supplement || scope.purpose.trim() ? '' : '请输入调查目的。',
  }
}

export function diligenceFollowup(content: string) {
  if (content.startsWith('当前可用原件无法核实调查主体。请用「补充尽调」'))
    return '现有材料无法核实调查主体。请核对法定名称，或补充企业标识、对应原件及其可用日期。'
  if (content.startsWith('请用「补充尽调」提供：'))
    return content.replace('请用「补充尽调」提供：', '请补充')
  if (content === '请用「补充尽调」核对企业名称、调查日期和时区。')
    return '请核对企业名称、调查截止日和时区。'
  if (content === '请用「补充尽调」提供或选择本会话的 PDF、XLSX 附件。')
    return '请添加一份 PDF 或 XLSX 材料，也可以选择本会话中已上传的文件。'
  if (content.startsWith('试点受理公开披露和合成资料。请用「补充尽调」'))
    return '请选择材料类别。此工作区受理公开披露和合成资料。'
  if (content === '有同名附件，请在本轮明确选中其中一份。')
    return '有同名附件，请从中选定一份。'
  return ''
}

export const isDiligenceFile = (name: string) => /\.(pdf|xlsx)$/i.test(name)

export const isDiligenceReport = (content: string) => /^# +尽职调查初筛底稿[ \t]*(?:\r?\n|$)/.test(content.trimStart())
