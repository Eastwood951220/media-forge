import { App } from 'antd'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  fetchDailyRecommendations,
  refreshDailyRecommendations,
  saveAndStoreDailyRecommendations,
  saveDailyRecommendations,
} from '@/api/content/dailyRecommendations'
import {
  fetchRankingRecommendations,
  refreshRankingRecommendations,
} from '@/api/content/dailyRecommendations/rankings'
import { useImageBlurStore } from '@/stores/useImageBlurStore'
import DailyRecommendationPage from '../DailyRecommendationPage'

const { navigate } = vi.hoisted(() => ({ navigate: vi.fn() }))
vi.mock('@tanstack/react-router', () => ({ useNavigate: () => navigate }))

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

const dailyRow = {
  id: 'daily-1',
  source_key: 'https://javdb.com/v/daily1',
  source_url: 'https://javdb.com/v/daily1',
  code: 'DAILY-001',
  title: 'DAILY-001 每日推荐',
  cover: 'https://c0.jdbstatic.com/covers/da/daily1.jpg',
  rating: 4.2,
  rating_count: 100,
  release_date: '2026-12-19',
  tags: ['含中字磁链', '今日新种'],
  labels: ['today_new'],
  label_texts: ['今日新种'],
  event_date: '2026-12-19',
  fetched_date: '2026-12-19',
  page_number: 1,
  position: 1,
  saved: false,
  movie_id: null,
  saved_at: null,
  storage_task_id: null,
  created_at: '2026-12-19T00:00:00+08:00',
  updated_at: '2026-12-19T00:00:00+08:00',
}

const rankingRow = {
  ...dailyRow,
  id: 'rank-1',
  source_key: 'https://javdb.com/v/hot001',
  source_url: 'https://javdb.com/v/hot001',
  code: 'HOT-001',
  title: 'HOT-001 热播影片',
  cover: 'https://c0.jdbstatic.com/covers/ho/hot001.jpg',
  rating: 4.73,
  rating_count: 616,
  tags: ['含中字磁链'],
  labels: [],
  label_texts: [],
  rank: 3,
  tab: 'playback',
}

function dailyResponse() {
  return {
    rows: [dailyRow],
    total: 1,
    all_total: 1,
    page: 1,
    limit: 24,
    counts: {
      today_new: 1,
      today_first: 0,
      yesterday_new: 0,
      yesterday_first: 0,
      day_before_yesterday: 0,
    },
    last_refreshed_at: '2026-12-19T08:30:00+08:00',
  }
}

function rankingResponse(params: { tab?: string; page?: number; limit?: number } = {}) {
  return {
    rows: [{ ...rankingRow, tab: params.tab ?? 'playback' }],
    total: 1,
    all_total: 1,
    page: params.page ?? 1,
    limit: params.limit ?? 24,
    last_refreshed_at: '2026-12-20T09:00:00+08:00',
    tab: params.tab ?? 'playback',
  }
}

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

describe('DailyRecommendationPage ranking tabs', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useImageBlurStore.setState({ enabled: true })
    vi.mocked(fetchDailyRecommendations).mockResolvedValue(dailyResponse() as never)
    vi.mocked(refreshDailyRecommendations).mockResolvedValue({
      count: 1,
      pages_fetched: 1,
      today_count: 1,
      yesterday_count: 0,
      last_refreshed_at: '2026-12-19T08:30:00+08:00',
    } as never)
    vi.mocked(fetchRankingRecommendations).mockImplementation(
      async (params) => rankingResponse(params) as never,
    )
    vi.mocked(refreshRankingRecommendations).mockResolvedValue({
      count: 1,
      pages_fetched: 2,
      last_refreshed_at: '2026-12-20T09:10:00+08:00',
    } as never)
    vi.mocked(saveDailyRecommendations).mockResolvedValue({
      rows: [{ ...rankingRow, saved: true, movie_id: 'movie-1' }],
      movie_ids: ['movie-1'],
    } as never)
    vi.mocked(saveAndStoreDailyRecommendations).mockResolvedValue({
      rows: [{ ...rankingRow, saved: true, movie_id: 'movie-1', storage_task_id: 'task-1' }],
      movie_ids: ['movie-1'],
      storage_task: { id: 'task-1', status: 'queued' },
    } as never)
  })

  it('loads 热播 with period filters, rank badge, refresh, save and batch store actions', async () => {
    const user = userEvent.setup()
    renderPage()

    expect(await screen.findByRole('tab', { name: '热播' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'TOP250' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: '排行' })).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: '热播' }))
    await waitFor(() => {
      expect(fetchRankingRecommendations).toHaveBeenCalledWith({
        tab: 'playback',
        period: 'daily',
        page: 1,
        limit: 24,
      })
    })

    const panel = screen.getByRole('tabpanel', { name: '热播' })
    const card = await within(panel).findByTestId('recommendation-card')
    expect(within(card).getByText('HOT-001 热播影片')).toBeInTheDocument()
    expect(within(card).getByText('#3')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '周榜' }))
    await waitFor(() => {
      expect(fetchRankingRecommendations).toHaveBeenCalledWith({
        tab: 'playback',
        period: 'weekly',
        page: 1,
        limit: 24,
      })
    })

    await user.click(screen.getByRole('button', { name: '热播手动刷新' }))
    await waitFor(() => {
      expect(refreshRankingRecommendations).toHaveBeenCalledWith({
        tab: 'playback',
        period: 'weekly',
      })
    })

    await user.click(
      within(await within(panel).findByTestId('recommendation-card')).getByRole('button', {
        name: '保存',
      }),
    )
    await waitFor(() => expect(saveDailyRecommendations).toHaveBeenCalledWith(['rank-1']))

    await user.click(screen.getByRole('checkbox', { name: '选择 HOT-001' }))
    await user.click(
      within(screen.getByRole('group', { name: '批量操作' })).getByRole('button', {
        name: '保存并存储',
      }),
    )
    await waitFor(() => expect(saveAndStoreDailyRecommendations).toHaveBeenCalledWith(['rank-1']))
  })

  it('limits TOP250 filters to 全部 and years', async () => {
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('tab', { name: 'TOP250' }))
    await waitFor(() => {
      expect(fetchRankingRecommendations).toHaveBeenCalledWith({
        tab: 'top250',
        page: 1,
        limit: 24,
      })
    })
    expect(screen.queryByRole('button', { name: '日榜' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '月榜' })).not.toBeInTheDocument()

    const yearSelect = screen.getByRole('combobox', { name: 'TOP250 年份筛选' })
    expect(yearSelect).toBeInTheDocument()
    await user.click(yearSelect)
    expect(await screen.findByRole('option', { name: '全部' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '2025' })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: '有码' })).not.toBeInTheDocument()
    expect(screen.queryByRole('option', { name: '无码' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('option', { name: '2025' }))
    await waitFor(() => {
      expect(fetchRankingRecommendations).toHaveBeenCalledWith({
        tab: 'top250',
        year: 2025,
        page: 1,
        limit: 24,
      })
    })
  })

  it('renders 排行 categories and periods without 演员月榜', async () => {
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('tab', { name: '排行' }))
    await waitFor(() => {
      expect(fetchRankingRecommendations).toHaveBeenCalledWith({
        tab: 'ranking',
        category: 'censored',
        period: 'daily',
        page: 1,
        limit: 24,
      })
    })
    expect(screen.queryByRole('button', { name: '演员月榜' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '有码' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '无码' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '欧美' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'FC2' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '无码' }))
    await waitFor(() => {
      expect(fetchRankingRecommendations).toHaveBeenCalledWith({
        tab: 'ranking',
        category: 'uncensored',
        period: 'daily',
        page: 1,
        limit: 24,
      })
    })
    await user.click(screen.getByRole('button', { name: '月榜' }))
    await waitFor(() => {
      expect(fetchRankingRecommendations).toHaveBeenCalledWith({
        tab: 'ranking',
        category: 'uncensored',
        period: 'monthly',
        page: 1,
        limit: 24,
      })
    })
  })
})
