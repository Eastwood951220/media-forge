import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ColumnsType } from 'antd/es/table'
import { beforeEach, describe, expect, it } from 'vitest'
import BaseListPage from '..'

interface Row {
  id: string
  name: string
}

const columns: ColumnsType<Row> = [
  { title: '名称', dataIndex: 'name', key: 'name' },
  {
    title: '操作',
    key: 'action',
    fixed: 'right',
    render: () => null,
  },
]

describe('BaseListPage column settings', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('keeps fixed-right columns last, visible, and locked in column settings', async () => {
    window.localStorage.setItem(
      'media-forge:list-columns:test',
      JSON.stringify({ order: ['action', 'name'], hidden: ['action'] }),
    )
    const user = userEvent.setup()
    render(
      <BaseListPage<Row>
        rowKey="id"
        columnSettingsKey="test"
        columns={columns}
        dataSource={[{ id: '1', name: 'A' }]}
      />,
    )

    await user.click(screen.getByLabelText('列设置'))
    const items = await screen.findAllByTestId(/^column-settings-item-/)
    expect(items.map((item) => item.getAttribute('data-column-key'))).toEqual(['name', 'action'])

    const actionItem = screen.getByTestId('column-settings-item-action')
    const actionCheckbox = within(actionItem).getByRole('checkbox')
    expect(actionCheckbox).toBeChecked()
    expect(actionCheckbox).toBeDisabled()

    const headers = screen.getAllByRole('columnheader')
    expect(headers.at(-1)).toHaveTextContent('操作')
  })
})
