// @vitest-environment jsdom
import assert from 'node:assert/strict'
import { test, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import * as vue from 'vue'
import App from '../../../src/App.vue'
import ThemeSwitcher from '../../../src/shared/components/ThemeSwitcher.vue'
import { installAuthRouting, router } from '../../../src/router'

const dependencies = vi.hoisted(() => ({ route: undefined, auth: undefined }))
vi.mock('vue-router', async original => ({ ...await original(), useRoute: () => dependencies.route }))
vi.mock('../../../src/shared/identity/useAuth', async original => ({ ...await original(), useAuth: () => dependencies.auth }))

test('direct home navigation resolves while the initial identity request is pending', async () => {
  const phase = vue.ref('unknown')
  let finish
  const pendingIdentity = new Promise(resolve => { finish = resolve })
  const auth = {
    phase,
    user: vue.ref(null),
    bootstrap: vi.fn(() => {
      phase.value = 'checking'
      return pendingIdentity
    }),
  }
  installAuthRouting(auth)
  const navigation = router.push('/')
  try {
    await vi.waitFor(() => assert.equal(router.currentRoute.value.name, 'agent-home'), { timeout: 300 })
    assert.equal(phase.value, 'checking')
    assert.equal(auth.bootstrap.mock.calls.length, 1)
  } finally {
    finish()
    await navigation
  }
})

test('same login keeps assistant drafts across public and admin navigation; new epoch destroys them', async () => {
  const route = vue.reactive({ name: 'agent-conversation', meta: { private: true, conversationWorkspace: 'conversation_assistant' } })
  const auth = {
    user: vue.ref({ user_id: 'a' }), phase: vue.ref('authenticated'), epoch: vue.ref(1),
    permissions: vue.ref(['monitoring.read']), storageAvailable: vue.ref(true),
  }
  const drafts = []
  let destroyed = 0
  const Conversation = vue.defineComponent({ name: 'AgentConversationView', setup() {
    const draft = vue.ref('')
    drafts.push(draft)
    vue.onUnmounted(() => destroyed++)
    return () => vue.h('textarea', { value: draft.value })
  } })
  const Public = vue.defineComponent({ setup: () => () => vue.h('div', 'public') })
  const current = vue.shallowRef(Conversation)
  const RouterView = vue.defineComponent({ setup: (_, { slots }) => () => slots.default({ Component: current.value }) })
  const RouterLink = vue.defineComponent({ setup: (_, { slots }) => () => vue.h('a', slots.default?.()) })
  dependencies.route = route
  dependencies.auth = auth
  const app = mount(App, { global: { stubs: { RouterView, RouterLink, PlatformBrand: Public, AccountMenu: Public } } })
  try {
    drafts[0].value = 'private unsent draft'
    route.name = 'agent-plaza'; route.meta.private = false; current.value = Public
    await vue.nextTick()
    assert.equal(destroyed, 0, 'ordinary navigation must deactivate, not destroy, the cache')
    route.name = 'admin-overview'
    route.meta = { private: true, admin: true, permission: 'monitoring.read' }
    current.value = Public
    await vue.nextTick()
    assert.equal(destroyed, 0, 'the admin view must leave the client cache mounted')
    assert.equal(app.find('textarea').exists(), false)
    route.meta = { private: true, conversationWorkspace: 'conversation_assistant' }
    route.name = 'agent-conversation'; route.meta.private = true; current.value = Conversation
    await vue.nextTick()
    assert.equal(drafts.length, 1)
    assert.equal(drafts[0].value, 'private unsent draft')
    route.name = 'agent-due-diligence'; route.meta.conversationWorkspace = 'due_diligence'
    await vue.nextTick()
    assert.equal(drafts.length, 2, 'the same conversation component needs separate workspace instances')
    assert.equal(app.get('textarea').element.value, '')
    drafts[1].value = 'unfinished diligence'
    route.name = 'agent-conversation'; route.meta.conversationWorkspace = 'conversation_assistant'
    await vue.nextTick()
    assert.equal(app.get('textarea').element.value, 'private unsent draft')
    auth.epoch.value++; auth.user.value = { user_id: 'b' }
    await vue.nextTick()
    assert.equal(destroyed, 2)
    assert.equal(drafts.length, 3)
    assert.equal(drafts[2].value, '')
  } finally { app.unmount() }
})

test('the theme choice applies across headers and is saved for the next visit', async () => {
  const header = mount(ThemeSwitcher)
  const conversationHeader = mount(ThemeSwitcher)
  try {
    assert.equal(header.get('[aria-label="浅色主题"]').attributes('aria-pressed'), 'true')
    await header.get('[aria-label="黑夜主题"]').trigger('click')
    assert.equal(document.documentElement.dataset.theme, 'dark')
    assert.equal(localStorage.getItem('agent-platform-theme'), 'dark')
    assert.equal(conversationHeader.get('[aria-label="黑夜主题"]').attributes('aria-pressed'), 'true')
    await conversationHeader.get('[aria-label="浅色主题"]').trigger('click')
    assert.equal(header.get('[aria-label="浅色主题"]').attributes('aria-pressed'), 'true')
    assert.equal(document.documentElement.dataset.theme, 'light')
  } finally {
    header.unmount()
    conversationHeader.unmount()
    localStorage.removeItem('agent-platform-theme')
    delete document.documentElement.dataset.theme
  }
})

test('login verification offers retry when the identity check has failed', async () => {
  dependencies.route = vue.reactive({ name: 'agent-conversation', meta: { private: true } })
  const phase = vue.ref('checking')
  const revalidate = vi.fn(() => { phase.value = 'checking' })
  dependencies.auth = { phase, revalidate, user: vue.ref(null), epoch: vue.ref(1), storageAvailable: vue.ref(true) }
  const RouterView = vue.defineComponent({ setup: (_, { slots }) => () => slots.default({ Component: null }) })
  const RouterLink = vue.defineComponent({ setup: (_, { slots }) => () => vue.h('a', slots.default?.()) })
  const app = mount(App, { global: { stubs: { RouterView, RouterLink } } })
  try {
    assert.equal(app.get('#verification-title').text(), '正在确认登录状态')
    assert.equal(app.get('.verification-actions button').element.disabled, true)
    phase.value = 'unconfirmed'
    await vue.nextTick()
    assert.equal(app.get('#verification-title').text(), '暂时无法确认登录状态')
    await app.get('.verification-actions button').trigger('click')
    assert.equal(revalidate.mock.calls.length, 1)
    assert.equal(app.get('.verification-actions button').element.disabled, true)
  } finally { app.unmount() }
})
