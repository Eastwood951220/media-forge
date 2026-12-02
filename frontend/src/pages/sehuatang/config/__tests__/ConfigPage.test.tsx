import { render, screen, waitFor } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App } from 'antd'
import ConfigPage from '../ConfigPage'
vi.mock('@/api/sehuatang/accounts', () => ({
  fetchAccounts: async () => ({ items: [], credential_key_ready: false }),
}))

describe('Sehuatang config page', () => {
  it('shows configuration scope and missing key without future-feature placeholders', async () => {
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <App>
          <ConfigPage />
        </App>
      </QueryClientProvider>,
    )
    await waitFor(() => expect(screen.getByText(/FORUM_CREDENTIAL_KEY/)).toBeInTheDocument())
    expect(screen.getByRole('heading', { name: '色花堂配置' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /新增账号/ })).toBeDisabled()
    expect(screen.queryByRole('button', { name: '立即回帖' })).not.toBeInTheDocument()
  })
})
