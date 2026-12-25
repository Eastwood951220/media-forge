import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { expect, it, vi } from 'vitest'
import {
  JobsPage,
  SubscriptionsPage,
} from '../src/pages/sehuatang/catalog/CatalogPage'
import { addCollection, listCatalog } from '@/api/sehuatang/catalog'

vi.mock('@/api/sehuatang/accounts', () => ({
  fetchAccounts: async () => ({
    items: [{ id: 'account', enabled: true, paused: false }],
  }),
}))
vi.mock('@/api/sehuatang/catalog', () => ({
  listCatalog: vi.fn(async (_id, section) =>
    section === 'subscriptions'
      ? { items: [{ id: 4, fid: '12', keyword: '旅行' }], total: 1 }
      : { items: [], total: 0 },
  ),
  addCollection: vi.fn(),
  addSubscription: vi.fn(),
  removeSubscription: vi.fn(),
  retryCollection: vi.fn(),
  cancelCollection: vi.fn(),
}))
function mount(Page: typeof JobsPage) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Page />
    </QueryClientProvider>,
  )
}
it('creates a bounded collection from the task page', async () => {
  mount(JobsPage)
  fireEvent.change(screen.getByLabelText('板块 ID'), {
    target: { value: '12' },
  })
  const button = screen.getByRole('button', { name: '创建采集任务' })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
  await waitFor(() =>
    expect(addCollection).toHaveBeenCalledWith('account', {
      fid: '12',
      page: 1,
      last_page: 1,
      interval_hours: 0,
    }),
  )
})
it('opens the selected subscription feed', async () => {
  mount(SubscriptionsPage)
  fireEvent.click(await screen.findByRole('button', { name: '查看新帖' }))
  await waitFor(() =>
    expect(listCatalog).toHaveBeenCalledWith(
      'account',
      'topics',
      expect.objectContaining({ sid: 4 }),
    ),
  )
})
