import { render, screen, waitFor, fireEvent, act } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App } from 'antd'
import ConfigPage from '../ConfigPage'
const source = vi.hoisted(() => ({ items: [] as Record<string, unknown>[], ready: false }))
vi.mock('@/api/sehuatang/accounts', () => ({
  fetchAccounts: async () => ({
    items: source.items.map((r) => ({ ...r })),
    credential_key_ready: source.ready,
  }),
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
    expect(screen.queryByRole('button', { name: /新增账号/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '保存配置' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: '立即回帖' })).not.toBeInTheDocument()
  })
})

it('edits a single account inline and background refresh does not erase draft fields', async () => {
  source.ready = true
  source.items = [
    {
      id: 'single',
      name: '色花堂',
      auth_mode: 'password',
      username: 'original',
      question_id: 0,
      has_password: true,
      has_answer: false,
      has_cookies: false,
      enabled: false,
      signin_enabled: true,
      reply_enabled: false,
      reply_count: 1,
      board_ids: [],
      reply_messages: [],
      config_version: 1,
      session_status: 'authenticated',
      paused: false,
      signin_window_start: 0,
      signin_window_end: 1440,
      reply_window_start: 0,
      reply_window_end: 1440,
    },
  ]
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <App>
        <ConfigPage />
      </App>
    </QueryClientProvider>,
  )
  await waitFor(() => expect(screen.getByLabelText('用户名')).toHaveValue('original'))
  expect(screen.queryByRole('columnheader', { name: '账号' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /新增账号/ })).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('用户名'), { target: { value: 'unsaved draft' } })
  await act(async () => {
    await client.invalidateQueries({ queryKey: ['sehuatang'] })
  })
  expect(screen.getByLabelText('用户名')).toHaveValue('unsaved draft')
  source.items = []
  source.ready = false
})
