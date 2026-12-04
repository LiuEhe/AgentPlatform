import { FileSearch, MessagesSquare, PanelsTopLeft, ScanLine, ShieldCheck } from '@lucide/vue'
import type { AgentMetadata } from '../../api/agents'
import { AML_CONVERSATION_WORKSPACE } from '../conversation-assistant/types'

const conversationRoute = '/agents/conversation-assistant'
export const featuredAgentId = 'due_diligence'

const entries = [
  {
    id: 'conversation_assistant', to: conversationRoute, icon: MessagesSquare,
    kind: '对话型', tags: ['多轮对话', '文件讨论', '写作整理'], action: '进入会话助手',
    artwork: { theme: 'conversation', caption: '对话工作台', heading: '上下文', items: ['讨论问题', '整理材料'] },
  },
  {
    id: featuredAgentId, to: '/agents/due-diligence', icon: FileSearch,
    kind: '任务型', tags: ['企业初筛', '财务核对', '证据定位'], action: '进入尽职调查助手',
    artwork: { theme: 'diligence', caption: '初筛工作底稿', heading: '证据索引', items: ['核对主体', '复核披露'] },
  },
  {
    id: 'institution_review', to: '/agents/institution-review', icon: ShieldCheck,
    kind: '任务型', tags: ['制度对照', '术语检查', '报告导出'], action: '进入制度审核',
    artwork: { theme: 'review', caption: '制度审查底稿', heading: '条款依据', items: ['对照标准', '定位条款'] },
  },
  {
    id: AML_CONVERSATION_WORKSPACE, to: '/agents/anti-money-laundering', icon: ScanLine,
    kind: '任务型', tags: ['流水核对', '扫描尽调', '人工复核'], action: '进入反洗钱报告助手',
    artwork: { theme: 'aml', caption: '反洗钱审核报告', heading: '交易证据', items: ['复算收付', '复核草稿'] },
  },
]

type Presentation = Omit<(typeof entries)[number], 'id'>
export type DirectoryAgent = AgentMetadata & Omit<Presentation, 'to' | 'kind'> & { to?: string; kind?: string }

export function getDirectoryAgents(metadata: readonly AgentMetadata[]): DirectoryAgent[] {
  const registered = new Map(metadata.map(agent => [agent.agent_id, agent]))
  const configured: DirectoryAgent[] = entries.flatMap(({ id, ...presentation }) => {
    const agent = registered.get(id)
    if (!agent) return []
    registered.delete(id)
    return [{ ...agent, ...presentation }]
  })
  return configured.concat(Array.from(registered.values(), agent => ({
    ...agent, icon: PanelsTopLeft, tags: [], action: '未配置工作区',
    artwork: { theme: 'generic', caption: '智能体', heading: agent.name, items: [] },
  })))
}
