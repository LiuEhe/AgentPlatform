import type { FileView, MessageView } from './types'

const SECTION = /^## (.+)$/gm
const MATERIALS = '材料与覆盖'
const FINAL = '# 反洗钱审核定稿'
const RETURNED = '# 反洗钱审核退回补查'
const GAP = '# 反洗钱待补材料清单'

function field(markdown: string, label: string) {
  return markdown.match(new RegExp('^\\*\\*' + label + '\\*\\*[ \\t]*(.+)$', 'm'))?.[1]?.trim() ?? ''
}

function status(message: MessageView) {
  if (message.role !== 'assistant') return undefined
  const body = message.content.trim()
  const heading = body.split(/\r?\n/, 1)[0]
  if (heading === FINAL && field(body, '复核状态') === '已确认') return 'final'
  if (heading === RETURNED || heading === GAP || body.startsWith('待补审核材料。')) return 'supplement'
  if (message.run_id && field(body, '草稿运行 ID') === message.run_id && field(body, '复核状态') === '待人工复核') return 'review'
  if (body.startsWith('待补调查范围。')) return 'intake'
  return undefined
}

function parseSections(markdown: string) {
  const headings = [...markdown.matchAll(SECTION)]
  return headings.map((heading, index) => ({
    title: heading[1]!.trim(),
    text: markdown.slice(heading.index + heading[0].length, headings[index + 1]?.index ?? markdown.length).trim(),
  }))
}

function readFindings(markdown: string) {
  const findings: { label: string; title: string; reasons: string[]; fileIds: string[] }[] = []
  for (const line of markdown.split('\n')) {
    const root = line.match(/^- \*\*(.+?)\*\*\s+(.+)$/)
    if (root) {
      findings.push({ label: root[1]!, title: root[2]!, reasons: [], fileIds: [] })
    } else if (line.startsWith('  - ')) {
      const finding = findings.at(-1)
      if (!finding) continue
      const id = line.match(/（引用 ([^：:）]+)[:：]/)?.[1]
      if (id) {
        if (!finding.fileIds.includes(id)) finding.fileIds.push(id)
      } else {
        finding.reasons.push(line.slice(4))
      }
    }
  }
  return findings
}

export function readAmlReview(messages: MessageView[], files: FileView[], selectedIds: string[], processing = false) {
  const recent = [...messages].reverse()
  const current = recent.find(message => Boolean(status(message)))
  const phase = current ? status(current) : 'intake'
  const markdown = current?.content.replace(/\r\n/g, '\n').trim() ?? ''
  const sectionBody = phase === 'review'
    ? markdown.replace(/\n{2}\*\*草稿运行 ID\*\*[^\n]*\n{2}\*\*复核状态\*\* 待人工复核$/, '')
    : markdown
  const sections = parseSections(sectionBody)
  const part = (title: string) => sections.find(section => section.title === title)?.text ?? ''
  const coverage = part(MATERIALS)
  const submission = /^\s*(发起|补充)反洗钱审核(?:\r?\n|$)/
  const sourceRun = field(markdown, '原草稿运行 ID') || current?.run_id
  const history = current ? recent.slice(recent.indexOf(current) + 1) : recent
  const submitted = history.find(message =>
    message.role === 'user' && message.run_id === sourceRun && message.file_ids.length)
  const previous = history.find(message =>
    message.role === 'user' && message.file_ids.length && submission.test(message.content))
  const archivedIds = submitted?.file_ids ?? (
    coverage ? files.filter(file => coverage.includes('（引用 ' + file.file_id + ':')).map(file => file.file_id)
      : previous?.file_ids ?? []
  )
  const pending = recent[0]
  const pendingIds = processing && pending?.role === 'user' ? pending.file_ids : []
  const relevantIds = pendingIds.length ? pendingIds
    : phase === 'review' || phase === 'final' ? archivedIds
    : phase === 'supplement' ? [...new Set([...archivedIds, ...selectedIds])] : selectedIds
  const materials = relevantIds.flatMap(id => {
    const file = files.find(item => item.file_id === id)
    return file ? [file] : []
  })

  const overview = part('流水核对')
  const metrics = [
    { label: '交易笔数', value: overview.match(/^- 笔数 ([\d,]+)/m)?.[1] },
    { label: '收入合计', value: overview.match(/^- 收入 ([\d,.+-]+)/m)?.[1] },
    { label: '支出合计', value: overview.match(/^- 支出 ([\d,.+-]+)/m)?.[1] },
    { label: '期末余额', value: overview.match(/期末余额 ([\d,.+-]+)/)?.[1] },
  ]
  const extraSections = sections.filter(section => ![
    '原草稿正文', '流水核对', MATERIALS, '待审核事项', '待补材料与核查建议',
  ].includes(section.title))
  const note = field(markdown, '人工复核意见')
  const instructions = (markdown.startsWith('待补审核材料。') || markdown.startsWith('待补调查范围。'))
    ? markdown : ''
  const reportMarkdown = phase === 'final' && coverage
    ? markdown.replace(/^## 材料与覆盖[ \t]*\n[\s\S]*?(?=^#{1,2} |(?![\s\S]))/m, () => {
      const names = materials.map(file => '- ' + file.original_name.replace(/[\r\n]+/g, ' ')
        .replace(/[\\\x60*_[\]<>]/g, '\\$&'))
      return names.length ? '## 材料与覆盖\n\n' + names.join('\n') + '\n\n' : ''
    })
    : markdown
  return {
    phase, materials, metrics, overview, note, instructions, reportMarkdown, extraSections,
    reviewId: phase === 'review' ? current?.run_id ?? '' : '',
    scope: field(markdown, '调查范围'), verdict: field(markdown, '研判结果'),
    followup: part('待补材料与核查建议'), findings: readFindings(part('待审核事项')),
    completionId: current?.message_id,
  }
}
