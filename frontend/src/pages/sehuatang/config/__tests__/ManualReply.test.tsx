import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App } from 'antd'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import ConfigPage from '../ConfigPage'

const api = vi.hoisted(() => ({
  reply: vi.fn(async () => ({ message: '已排队，尚未发表' })),
  writesVerified: true,
  account: {
    id: 'a', enabled: true, paused: false, reply_enabled: true, signin_enabled: true,
    pause_reason: '',
    session_status: 'authenticated', board_ids: ['103'], reply_messages: ['感谢分享'],
    name: '色花堂', auth_mode: 'cookie', has_cookies: true,
    signin_window_start: 0, signin_window_end: 1440,
    reply_window_start: 0, reply_window_end: 1440,
    weekly_rest_days: ['2026-12-18'],
  },
}))
vi.mock('@/api/sehuatang/accounts', () => ({
  fetchAccounts: async () => ({ items: [{ ...api.account }], credential_key_ready: true, writes_verified: api.writesVerified }),
  reply: api.reply,
}))

function mount() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <App><ConfigPage /></App>
  </QueryClientProvider>)
}

describe('manual reply button', () => {
  it('is named 回帖, works on a rest day, and requires confirmation before queueing', async () => {
    mount()
    const button = await screen.findByRole('button', { name: '回帖' })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(button)
    expect(api.reply).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByRole('button', { name: '确认回帖' }))
    await waitFor(() => expect(api.reply).toHaveBeenCalledExactlyOnceWith('a'))
    expect(await screen.findByText('已排队，尚未发表')).toBeInTheDocument()
  })

  it('is disabled when login needs attention', async () => {
    api.account.session_status = 'needs_attention'
    await act(async () => mount())
    expect(await screen.findByRole('button', { name: '回帖' })).toBeDisabled()
    api.account.session_status = 'authenticated'
  })
})

it('explains historical pause after login succeeds without silently resuming', async () => {
  api.account.paused = true
  api.account.pause_reason = '会话或站点访问失败，请检测登录状态'
  mount()
  expect(await screen.findByText('登录已确认，自动任务仍处于暂停状态')).toBeInTheDocument()
  expect(screen.queryByText(api.account.pause_reason)).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: '恢复自动任务' })).toBeEnabled()
  expect(screen.getByRole('button', { name: /访\s*问/ })).toBeDisabled()
  api.account.paused = false
  api.account.pause_reason = ''
})

it('disables unverified replies without disabling daily visits', async () => {
  api.writesVerified = false
  mount()
  expect(await screen.findByText('回帖写入尚未验收，当前仅允许每日访问。')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '回帖' })).toBeDisabled()
  expect(screen.getByRole('button', { name: /访\s*问/ })).toBeEnabled()
  api.writesVerified = true
})
