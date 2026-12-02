import { render, screen, waitFor, act } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App } from 'antd'
import HistoryPage from '../HistoryPage'
import { useAuthStore } from '@/stores/useAuthStore'
const ownerState = vi.hoisted(() => ({ name: '已删除的测试账号' }))
vi.mock('@/api/sehuatang/accounts', () => ({
  fetchAccounts: async () => ({ items: [], credential_key_ready: false }),
  fetchDailyActions: async () => ({
    items: [
      {
        id: 'a',
        account_id: null,
        account_name_snapshot: ownerState.name,
        local_date: '2026-12-02',
        kind: 'reply',
        status: 'unknown',
        scheduled_at: '2026-12-02T04:00:00Z',
        message_snapshot: '示例回复',
        safe_message: '结果不明确',
      },
    ],
    total: 1,
    page: 1,
    size: 20,
  }),
}))
describe('Daily operation history', () => {
  it('keeps deleted-account history and warns that unknown posts cannot be resent', async () => {
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <App>
          <HistoryPage />
        </App>
      </QueryClientProvider>,
    )
    await waitFor(() => expect(screen.getByText('已删除的测试账号')).toBeInTheDocument())
    expect(screen.getByRole('heading', { name: '色花堂操作历史' })).toBeInTheDocument()
    expect(screen.getByText('示例回复')).toBeInTheDocument()
    expect(screen.getByText('结果不明，禁止重发')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '强制重发' })).not.toBeInTheDocument()
  })
})

it('does not reuse another login session history in the same QueryClient', async () => {
  ownerState.name = 'ACCOUNT_A'
  useAuthStore.getState().setLoginState('SYNTHETIC_A')
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 300000 } },
  })
  render(
    <QueryClientProvider client={client}>
      <App>
        <HistoryPage />
      </App>
    </QueryClientProvider>,
  )
  await waitFor(() => expect(screen.getByText('ACCOUNT_A')).toBeInTheDocument())
  await act(async () => {
    ownerState.name = 'ACCOUNT_B'
    useAuthStore.getState().setLoginState('SYNTHETIC_B')
  })
  expect(screen.queryByText('ACCOUNT_A')).not.toBeInTheDocument()
  await waitFor(() => expect(screen.getByText('ACCOUNT_B')).toBeInTheDocument())
  useAuthStore.getState().logout()
})
