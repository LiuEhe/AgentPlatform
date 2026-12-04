// @vitest-environment jsdom
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { expect, test, vi } from 'vitest'
import AdminOverviewView from '../../../src/admin/views/AdminOverviewView.vue'
import { getOverview, listInvocations } from '../../../src/admin/api'

vi.mock('../../../src/admin/api', () => ({ getOverview: vi.fn(), listInvocations: vi.fn() }))
vi.mock('../../../src/shared/identity/useAuth', () => ({
  useAuth: () => ({ captureAdmin: () => ({}), isCurrent: () => true }),
}))

test('opens the dashboard by default and switches views without refetching or losing the filter range', async () => {
  getOverview.mockResolvedValue({
    total: 1, root_count: 1, child_count: 0, running: 0, succeeded: 0, failed: 1,
    cancelled: 0, interrupted: 0, success_rate: 0, p95_duration_ms: 12,
    errors: [{ error_code: 'MODEL_TIMEOUT', count: 1 }], timeline: [],
  })
  listInvocations.mockResolvedValue({ items: [] })
  const wrapper = mount(AdminOverviewView, { global: { stubs: { RouterLink: RouterLinkStub } } })
  try {
    await flushPromises()
    const dashboard = () => wrapper.find('[aria-label="图表仪表盘"]')
    expect(dashboard().exists()).toBe(true)
    expect(dashboard().text()).toContain('0%')
    const failed = wrapper.findAllComponents(RouterLinkStub)
      .find(link => link.props('to').query?.status === 'failed')
    expect(failed.props('to').query).toMatchObject({ ...getOverview.mock.calls[0][0], status: 'failed' })
    await wrapper.findAll('button').find(button => button.text() === '摘要').trigger('click')
    expect(dashboard().exists()).toBe(false)
    await wrapper.findAll('button').find(button => button.text() === '仪表盘').trigger('click')
    expect(dashboard().exists()).toBe(true)
    expect(getOverview).toHaveBeenCalledTimes(1)
  } finally {
    wrapper.unmount()
  }
})
