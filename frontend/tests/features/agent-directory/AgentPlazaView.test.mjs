// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { listAgents } from '../../../src/client/api/agents'
import AgentPlazaView from '../../../src/client/views/AgentPlazaView.vue'
import { router as applicationRouter } from '../../../src/router'

vi.mock('../../../src/client/api/agents', () => ({ listAgents: vi.fn() }))

const conversation = { agent_id: 'conversation_assistant', name: '会话助手', description: '讨论与整理材料。' }
const diligence = { agent_id: 'due_diligence', name: '尽职调查助手', description: '来自目录接口的证据核对说明。' }
const review = { agent_id: 'institution_review', name: '制度审核', description: '检查制度条款。' }
const aml = { agent_id: 'anti_money_laundering', name: '反洗钱报告助手', description: '来自目录接口的反洗钱说明。' }
const unknown = { agent_id: 'unregistered', name: '新登记智能体', description: '来自后端的新增智能体。' }
let wrapper

beforeEach(() => listAgents.mockReset())
afterEach(() => wrapper?.unmount())

async function openDirectory() {
  const stub = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: applicationRouter.getRoutes().map(({ path, name, meta }) => ({ path, name, meta, component: stub })),
  })
  await router.push('/agents')
  wrapper = mount(AgentPlazaView, { global: { plugins: [router] } })
  await flushPromises()
  return router
}

test('both modes use a separate workspace entry for each conversational assistant', async () => {
  listAgents.mockResolvedValue([review, conversation, diligence])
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

test('shows the registered AML assistant in both layouts and opens its private conversation workspace', async () => {
  listAgents.mockResolvedValue([aml, review, conversation, diligence])
  const router = await openDirectory()

  expect(wrapper.findAll('.directory-deck h2')).toHaveLength(4)
  expect(wrapper.get('.directory-position').text()).toBe('02 / 04')
  expect(wrapper.get('button[aria-label="浏览反洗钱报告助手"]').exists()).toBe(true)
  await wrapper.get('button[data-view="grid"]').trigger('click')
  const card = wrapper.get('a[href="/agents/anti-money-laundering"]')
  expect(card.text()).toContain(aml.description)
  await card.trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.meta).toMatchObject({ private: true, conversationWorkspace: aml.agent_id })
})

test('backend entries without a workspace still appear with their name, description and availability', async () => {
  listAgents.mockResolvedValue([unknown])
  await openDirectory()

  const card = wrapper.get('.directory-card')
  expect(card.get('h2').text()).toBe(unknown.name)
  expect(card.text()).toContain(unknown.description)
  expect(card.text()).toContain('未配置工作区')
  expect(card.element.tagName).toBe('ARTICLE')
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
