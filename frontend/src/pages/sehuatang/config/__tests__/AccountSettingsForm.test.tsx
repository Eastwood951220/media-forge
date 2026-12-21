import { fireEvent, render, screen } from '@testing-library/react'
import { App } from 'antd'
import { describe, expect, it, vi } from 'vitest'
import AccountSettingsForm from '../components/AccountSettingsForm'
import type { AccountResponse } from '@/api/sehuatang/accounts'
import defaults from '../../../../../../shared/sehuatang_reply_messages.json'

function show(account?: AccountResponse) {
  render(
    <App>
      <AccountSettingsForm account={account} onSaved={vi.fn()} />
    </App>,
  )
  expect(screen.getByRole('switch', { name: '自动回帖' })).not.toBeChecked()
  fireEvent.click(screen.getByRole('switch', { name: '自动回帖' }))
}

describe('daily visit and default reply pool', () => {
  it('prefills editable defaults for a new account without enabling replies', async () => {
    show()
    expect(screen.getByText('每日访问')).toBeInTheDocument()
    const input = await screen.findByLabelText('回复语句池')
    expect(input).toHaveValue(defaults.join('\n'))
    fireEvent.change(input, { target: { value: '我的自定义回复' } })
    expect(input).toHaveValue('我的自定义回复')
  })

  it('preserves existing custom pool and only appends missing defaults on request', async () => {
    show({ id: 'a', reply_enabled: false, reply_messages: ['自定义回复'] } as AccountResponse)
    const input = await screen.findByLabelText('回复语句池')
    expect(input).toHaveValue('自定义回复')
    fireEvent.click(screen.getByRole('button', { name: '添加默认回复' }))
    expect(input).toHaveValue(['自定义回复', ...defaults].join('\n'))
    fireEvent.click(screen.getByRole('button', { name: '添加默认回复' }))
    expect(input).toHaveValue(['自定义回复', ...defaults].join('\n'))
  })
})

it('places persistent Chrome login instructions in the login method tooltip', async () => {
  render(<App><AccountSettingsForm onSaved={vi.fn()} /></App>)
  expect(screen.queryByText(/使用独立 Docker Chrome 的持久登录会话/)).not.toBeInTheDocument()
  expect(screen.queryByText(/在 Docker Chrome 中手动登录/)).not.toBeInTheDocument()
  fireEvent.mouseEnter(screen.getByRole('img', { name: 'question-circle' }))
  expect(await screen.findByRole('tooltip')).toHaveTextContent('不需要保存密码或 Cookie')
})
