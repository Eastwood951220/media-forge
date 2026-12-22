import { App } from 'antd'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  fetchDailyRecommendations,
} from '@/api/content/dailyRecommendations'
import {
  fetchRecommendationRefreshSchedules,
  updateRecommendationRefreshSchedules,
} from '@/api/content/dailyRecommendations/refreshSchedules'
import { useImageBlurStore } from '@/stores/useImageBlurStore'
import DailyRecommendationPage from '../DailyRecommendationPage'

vi.mock('@tanstack/react-router', () => ({ useNavigate: () => vi.fn() }))

vi.mock('@/api/content/dailyRecommendations', () => ({
  fetchDailyRecommendations: vi.fn(),
  refreshDailyRecommendations: vi.fn(),
  refreshDailyRecommendationMagnets: vi.fn(),
  saveDailyRecommendations: vi.fn(),
  saveAndStoreDailyRecommendations: vi.fn(),
}))

vi.mock('@/api/content/dailyRecommendations/rankings', () => ({
  fetchRankingRecommendations: vi.fn(),
  refreshRankingRecommendations: vi.fn(),
}))

vi.mock('@/api/content/dailyRecommendations/refreshSchedules', () => ({
  fetchRecommendationRefreshSchedules: vi.fn(),
  updateRecommendationRefreshSchedules: vi.fn(),
}))

const schedules = [
  {
    tab: 'daily',
    label: '每日推荐',
    enabled: true,
    schedule_type: 'daily',
    time_of_day: '00:15',
    weekdays: [],
    next_run_at: '2026-12-21T00:15:00+08:00',
    last_run_at: null,
    last_status: null,
    last_message: null,
  },
  {
    tab: 'playback',
    label: '热播',
    enabled: false,
    schedule_type: 'daily',
    time_of_day: '01:00',
    weekdays: [],
    next_run_at: null,
    last_run_at: null,
    last_status: null,
    last_message: null,
  },
  {
    tab: 'top250',
    label: 'TOP250',
    enabled: false,
    schedule_type: 'daily',
    time_of_day: '02:00',
    weekdays: [],
    next_run_at: null,
    last_run_at: null,
    last_status: null,
    last_message: null,
  },
  {
    tab: 'ranking',
    label: '排行',
    enabled: false,
    schedule_type: 'daily',
    time_of_day: '01:30',
    weekdays: [],
    next_run_at: null,
    last_run_at: null,
    last_status: null,
    last_message: null,
  },
]

const originalGetComputedStyle = window.getComputedStyle.bind(window)

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <App>
        <DailyRecommendationPage />
      </App>
    </QueryClientProvider>,
  )
}

describe('DailyRecommendationPage refresh schedule configuration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.spyOn(window, 'getComputedStyle').mockImplementation(
      (element) => originalGetComputedStyle(element),
    )
    useImageBlurStore.setState({ enabled: true })
    vi.mocked(fetchDailyRecommendations).mockResolvedValue({
      rows: [],
      total: 0,
      page: 1,
      limit: 24,
      counts: {
        today_new: 0,
        today_first: 0,
        yesterday_new: 0,
        yesterday_first: 0,
        day_before_yesterday: 0,
      },
      last_refreshed_at: null,
    } as never)
    vi.mocked(fetchRecommendationRefreshSchedules).mockResolvedValue(schedules as never)
    vi.mocked(updateRecommendationRefreshSchedules).mockImplementation(
      async (items) =>
        schedules.map((row) => {
          const updated = items.find((item) => item.tab === row.tab)
          return updated ? { ...row, ...updated, next_run_at: '2026-12-21T01:30:00+08:00' } : row
        }) as never,
    )
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('opens the configuration modal and loads all four tab schedules', async () => {
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('button', { name: '定时刷新配置' }))

    await waitFor(() => expect(fetchRecommendationRefreshSchedules).toHaveBeenCalledTimes(1))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('定时刷新配置')).toBeInTheDocument()
    const daily = await screen.findByTestId('refresh-schedule-daily')
    expect(within(daily).getByText('每日推荐')).toBeInTheDocument()
    expect(within(daily).getByRole('switch', { name: '每日推荐启用定时刷新' })).toBeChecked()
    expect(within(daily).getByLabelText('每日推荐刷新时间')).toHaveValue('00:15')
    const playback = screen.getByTestId('refresh-schedule-playback')
    expect(within(playback).getByRole('switch', { name: '热播启用定时刷新' })).not.toBeChecked()
    expect(screen.getByTestId('refresh-schedule-top250')).toBeInTheDocument()
    expect(screen.getByTestId('refresh-schedule-ranking')).toBeInTheDocument()
  })

  it('saves a weekly playback schedule with selected weekdays and time', async () => {
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('button', { name: '定时刷新配置' }))
    const dialog = await screen.findByRole('dialog')
    const playback = await screen.findByTestId('refresh-schedule-playback')

    await user.click(within(playback).getByRole('switch', { name: '热播启用定时刷新' }))
    await user.click(within(playback).getByText('每周'))
    await user.click(within(playback).getByRole('checkbox', { name: '周一' }))
    await user.click(within(playback).getByRole('checkbox', { name: '周三' }))
    fireEvent.change(within(playback).getByLabelText('热播刷新时间'), {
      target: { value: '01:30' },
    })

    await user.click(within(dialog).getByRole('button', { name: '保存' }))

    await waitFor(() => {
      expect(updateRecommendationRefreshSchedules).toHaveBeenCalledWith([
        {
          tab: 'daily',
          enabled: true,
          schedule_type: 'daily',
          time_of_day: '00:15',
          weekdays: [],
        },
        {
          tab: 'playback',
          enabled: true,
          schedule_type: 'weekly',
          time_of_day: '01:30',
          weekdays: [0, 2],
        },
        {
          tab: 'top250',
          enabled: false,
          schedule_type: 'daily',
          time_of_day: '02:00',
          weekdays: [],
        },
        {
          tab: 'ranking',
          enabled: false,
          schedule_type: 'daily',
          time_of_day: '01:30',
          weekdays: [],
        },
      ])
    })
  })

  it('blocks an enabled weekly schedule when no weekday is selected', async () => {
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('button', { name: '定时刷新配置' }))
    const dialog = await screen.findByRole('dialog')
    const top250 = await screen.findByTestId('refresh-schedule-top250')

    await user.click(within(top250).getByRole('switch', { name: 'TOP250启用定时刷新' }))
    await user.click(within(top250).getByText('每周'))
    await user.click(within(dialog).getByRole('button', { name: '保存' }))

    expect(await screen.findByText(/TOP250.*至少选择一天/)).toBeInTheDocument()
    expect(updateRecommendationRefreshSchedules).not.toHaveBeenCalled()
  })
})
