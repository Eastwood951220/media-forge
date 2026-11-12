import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import ScheduleFormDrawer from '../components/ScheduleFormDrawer'

function renderDrawer() {
  return render(
    <ScheduleFormDrawer
      open
      taskOptions={[{ id: 'task-1', name: 'Task 1' }]}
      submitting={false}
      onCancel={vi.fn()}
      onSubmit={vi.fn()}
    />,
  )
}

describe('ScheduleFormDrawer', () => {
  it('requires a weekday for weekly schedules', async () => {
    const user = userEvent.setup()
    renderDrawer()

    await user.type(screen.getByLabelText('名称'), 'Nightly')
    await user.click(screen.getByText('每周'))
    await user.click(screen.getByRole('button', { name: '保存' }))

    expect(await screen.findByText('请选择至少一天')).toBeInTheDocument()
  })

  it('clears the weekday error when switching back to daily', async () => {
    const user = userEvent.setup()
    renderDrawer()

    await user.type(screen.getByLabelText('名称'), 'Nightly')
    await user.click(screen.getByText('每周'))
    await user.click(screen.getByRole('button', { name: '保存' }))
    expect(await screen.findByText('请选择至少一天')).toBeInTheDocument()

    await user.click(screen.getByText('每天'))

    await waitFor(() => {
      expect(screen.queryByText('请选择至少一天')).not.toBeInTheDocument()
    })
  })

  it('uses a segmented storage mode and only shows the location input for single mode', async () => {
    const user = userEvent.setup()
    renderDrawer()

    await user.click(screen.getByLabelText('执行后自动存储'))
    expect(await screen.findByText('存储方式')).toBeInTheDocument()

    // Default mode is "single" so the location input is visible.
    expect(await screen.findByLabelText('存储位置')).toBeInTheDocument()

    // Switching to "multiple" hides the location input.
    await user.click(screen.getByText('多盘'))
    await waitFor(() => {
      expect(screen.queryByLabelText('存储位置')).not.toBeInTheDocument()
    })

    // Switching back to "single" restores it.
    await user.click(screen.getByText('单盘'))
    expect(await screen.findByLabelText('存储位置')).toBeInTheDocument()
  })
})

it('saves multiple tasks and the maximum actor count with the selected workflow', async () => {
  const user = userEvent.setup()
  const submit = vi.fn()
  render(<ScheduleFormDrawer open submitting={false} onCancel={vi.fn()} onSubmit={submit}
    taskOptions={[{ id: 'one', name: 'One' }, { id: 'two', name: 'Two' }]}
    editing={{
      id: 'schedule', name: 'Nightly', enabled: true, schedule_type: 'daily', time_of_day: '03:00',
      weekdays: [], auto_storage_enabled: true, storage_mode: 'single', selected_storage_location: null,
      task_count: 2, tasks: [{ id: 'one', name: 'One', is_skip: false }, { id: 'two', name: 'Two', is_skip: false }],
      last_triggered_at: null, next_run_at: null, latest_run_status: null, created_at: '', updated_at: null,
      postprocess_config: { only_unstored: true, min_rating: 4, max_actors: 2, require_chinese_sub: true,
        magnet_type: 'cracked', flow: 'scrape' },
    }} />)
  const max = await screen.findByLabelText(/最多演员数/)
  await user.clear(max)
  await user.type(max, '1')
  await user.click(screen.getByRole('button', { name: '保存' }))
  await waitFor(() => expect(submit).toHaveBeenCalled())
  expect(submit.mock.calls[0][0]).toMatchObject({ task_ids: ['one', 'two'],
    postprocess_config: { min_rating: 4, max_actors: 1, require_chinese_sub: true, flow: 'scrape' } })
})
