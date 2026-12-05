// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import { expect, test, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import LoginForm from '../../../src/client/features/auth/LoginForm.vue'
import { authKey } from '../../../src/shared/identity/useAuth'

test('a short password shows the project message and focuses the password without submitting', async () => {
  const login = vi.fn()
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
  })
  await router.push('/login')
  const wrapper = mount(LoginForm, { attachTo: document.body, global: {
    plugins: [router], provide: { [authKey]: { login, phase: ref('anonymous') } },
  } })
  try {
    await wrapper.get('input[autocomplete=username]').setValue('example')
    const password = wrapper.get('input[type=password]')
    await password.setValue('12345')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('form').element.noValidate).toBe(true)
    expect(wrapper.get('[role=alert]').text()).toContain('6 至 20')
    expect(document.activeElement).toBe(password.element)
    expect(login).not.toHaveBeenCalled()
    expect(password.element.value).toBe('12345')
  } finally {
    wrapper.unmount()
  }
})
