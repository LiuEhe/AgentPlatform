// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { listAgents } from '../../../src/api/agents'
import AgentPlazaView from '../../../src/views/AgentPlazaView.vue'

vi.mock('../../../src/api/agents', () => ({ listAgents: vi.fn() }))

const conversation = { agent_id: 'conversation_assistant', name: '会话助手', description: '讨论与整理材料。' }
const diligence = { agent_id: 'due_diligence', name: '尽职调查助手', description: '来自目录接口的证据核对说明。' }
const review = { agent_id: 'institution_review', name: '制度审核', description: '检查制度条款。' }
const unknown = { agent_id: 'unregistered', name: '未配置入口', description: '目录暂不展示。' }
let wrapper

beforeEach(() => listAgents.mockReset())
afterEach(() => wrapper?.unmount())

async function openDirectory() {
  const stub = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['/agents', '/agents/conversation-assistant', '/agents/due-diligence', '/agents/institution-review'].map(path => ({ path, component: stub })),
  })
  await router.push('/agents')
  wrapper = mount(AgentPlazaView, { global: { plugins: [router] } })
  await flushPromises()
  return router
}

test('both modes use a separate workspace entry for each conversational assistant', async () => {
  listAgents.mockResolvedValue([review, unknown, conversation, diligence])
  const router = await openDirectory()

  const cards = () => wrapper.findAll('.directory-deck h2').map(title => title.text())
  expect(cards()).toEqual(['会话助手', '尽职调查助手', '制度审核'])
  expect(wrapper.get('button[aria-label="浏览尽职调查助手"]').attributes('aria-current')).toBe('true')
  expect(wrapper.text()).toContain(diligence.description)

  await wrapper.get('button[data-view="grid"]').trigger('click')
  expect(wrapper.get('.agent-directory').attributes('data-mode')).toBe('grid')
  expect(wrapper.get('button[data-view="grid"]').attributes('aria-pressed')).toBe('true')
  expect(wrapper.find('button[aria-label="下一张卡片"]').exists()).toBe(false)
  expect(cards()).toEqual(['会话助手', '尽职调查助手', '制度审核'])

  await wrapper.get('button[data-view="carousel"]').trigger('click')
  expect(wrapper.get('button[aria-label="浏览尽职调查助手"]').attributes('aria-current')).toBe('true')
  const link = wrapper.findAll('a').find(anchor => anchor.text().includes(diligence.name))
  expect(link.attributes('href')).toBe('/agents/due-diligence')
  const ordinary = wrapper.findAll('a').find(anchor => anchor.text().includes(conversation.name))
  expect(ordinary.attributes('href')).toBe('/agents/conversation-assistant')
  await link.trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.path).toBe('/agents/due-diligence')
})

test('a failed request can be retried against an existing catalog without a due diligence entry', async () => {
  listAgents.mockRejectedValueOnce(new Error('暂时无法加载')).mockResolvedValueOnce([conversation])
  await openDirectory()

  expect(wrapper.get('[role="alert"]').text()).toContain('暂时无法加载')
  await wrapper.get('[role="alert"] button').trigger('click')
  await flushPromises()

  expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  expect(wrapper.findAll('.directory-deck h2').map(title => title.text())).toEqual(['会话助手'])
  expect(wrapper.find('button[aria-label="下一张卡片"]').exists()).toBe(false)
})
