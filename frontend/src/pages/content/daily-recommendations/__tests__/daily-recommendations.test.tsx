import { App } from 'antd'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  fetchDailyRecommendations,
  refreshDailyRecommendations,
  refreshDailyRecommendationMagnets,
  saveAndStoreDailyRecommendations,
  saveDailyRecommendations,
} from '@/api/content/dailyRecommendations'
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

const row = {
  id: 'rec-1',
  source_key: 'https://javdb.com/v/abc111',
  source_url: 'https://javdb.com/v/abc111',
  code: 'ABC-001',
  title: 'ABC-001 测试标题',
  cover: 'https://c0.jdbstatic.com/covers/ab/abc111.jpg',
  rating: 4.37,
  rating_count: 893,
  release_date: '2026-12-19',
  tags: ['含中字磁链', '今日新种'],
  labels: ['today_new'] as const,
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

function listResponse(overrides: Partial<typeof row> = {}) {
  return {
    rows: [{ ...row, ...overrides }],
    total: 1,
    page: 1,
    limit: 24,
    counts: { today_new: 1, today_first: 2, yesterday_new: 0, yesterday_first: 0, day_before_yesterday: 0 },
    last_refreshed_at: '2026-12-19T08:30:00+08:00',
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

describe('DailyRecommendationPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useImageBlurStore.setState({ enabled: true })
    vi.mocked(fetchDailyRecommendations).mockResolvedValue(listResponse() as never)
    vi.mocked(refreshDailyRecommendationMagnets).mockResolvedValue({ id: "run-1" } as never)
    vi.mocked(refreshDailyRecommendations).mockResolvedValue({
      count: 3,
      pages_fetched: 2,
      today_count: 2,
      yesterday_count: 1,
      last_refreshed_at: '2026-12-19T08:30:00+08:00',
    } as never)
    vi.mocked(saveDailyRecommendations).mockResolvedValue({
      rows: [{ ...row, saved: true, movie_id: 'movie-1' }],
      movie_ids: ['movie-1'],
    } as never)
    vi.mocked(saveAndStoreDailyRecommendations).mockResolvedValue({
      rows: [{ ...row, saved: true, movie_id: 'movie-1', storage_task_id: 'task-1' }],
      movie_ids: ['movie-1'],
      storage_task: { id: 'task-1', status: 'queued' },
    } as never)
  })

  it('renders JavDB-style cards, labels, rating, and source link', async () => {
    renderPage()

    await waitFor(() => {
      expect(fetchDailyRecommendations).toHaveBeenCalledWith(
        expect.objectContaining({ page: 1, limit: 24 }),
      )
    })
    const card = await screen.findByTestId('recommendation-card')
    expect(within(card).getByText('ABC-001 测试标题')).toBeInTheDocument()
    expect(within(card).getByText('4.37分')).toBeInTheDocument()
    expect(within(card).getByText('由893人评价')).toBeInTheDocument()
    expect(within(card).getByText('2026-12-19')).toBeInTheDocument()
    expect(within(card).getByText('含中字磁链')).toBeInTheDocument()
    expect(within(card).getByText('今日新种')).toBeInTheDocument()
    expect(within(card).getByRole('checkbox', { name: '选择 ABC-001' })).toBeInTheDocument()
    expect(within(card).getByRole('link', { name: 'ABC-001 测试标题' })).toHaveAttribute(
      'href',
      'https://javdb.com/v/abc111',
    )
    expect(screen.getByRole('button', { name: /今日新种\s*1/ })).toBeInTheDocument()
  })

  it('filters Chinese subtitles through the API and resets checked recommendations', async () => {
    const user = userEvent.setup()
    const plain = { ...row, id: 'rec-2', code: 'PLAIN-002', title: '普通磁链', tags: ['含磁链'] }
    vi.mocked(fetchDailyRecommendations).mockImplementation(async (params) => ({
      ...listResponse(),
      rows: params.has_chinese_sub ? [row] : [row, plain],
      total: params.has_chinese_sub ? 1 : 2,
    } as never))
    renderPage()
    const toggle = screen.getByRole('switch', { name: '中文字幕' })
    expect(toggle).not.toBeChecked()
    await user.click(await screen.findByRole('checkbox', { name: '选择 PLAIN-002' }))
    expect(screen.getByText('已选 1 项')).toBeInTheDocument()

    await user.click(toggle)
    await waitFor(() => expect(fetchDailyRecommendations).toHaveBeenLastCalledWith({
      page: 1, limit: 24, has_chinese_sub: true,
    }))
    expect(toggle).toBeChecked()
    await waitFor(() => expect(screen.queryByText('普通磁链')).not.toBeInTheDocument())
    expect(screen.getByText('已选 0 项')).toBeInTheDocument()

    await user.click(toggle)
    await waitFor(() => expect(fetchDailyRecommendations).toHaveBeenLastCalledWith({ page: 1, limit: 24 }))
    expect(await screen.findByText('普通磁链')).toBeInTheDocument()
  })

  it('renders and filters 前日推荐 and preserves the magnet update action', async () => {
    const user = userEvent.setup()
    vi.mocked(fetchDailyRecommendations).mockResolvedValue({
      ...listResponse(),
      counts: { today_new: 0, today_first: 0, yesterday_new: 0, yesterday_first: 0, day_before_yesterday: 1 },
      rows: [{ ...row, labels: ['day_before_yesterday_new'], label_texts: ['前日新种'],
        tags: ['含中字磁链', '前日新种'], saved: true, movie_id: 'movie-1' }],
    } as never)
    renderPage()
    const card = await screen.findByTestId('recommendation-card')
    expect(within(card).getByText('前日新种')).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: '更新磁链' })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: /前日推荐\s*1/ }))
    await waitFor(() => expect(fetchDailyRecommendations).toHaveBeenCalledWith({
      kind: 'day_before_yesterday', page: 1, limit: 24,
    }))
  })

  it('saves one card and refreshes the list', async () => {
    const user = userEvent.setup()
    renderPage()
    const card = await screen.findByTestId('recommendation-card')

    await user.click(within(card).getByRole('button', { name: '保存' }))

    await waitFor(() => {
      expect(saveDailyRecommendations).toHaveBeenCalledWith(['rec-1'])
    })
    await waitFor(() => {
      expect(fetchDailyRecommendations).toHaveBeenCalledTimes(2)
    })
  })

  it('saves and stores one card through the storage action', async () => {
    const user = userEvent.setup()
    renderPage()
    const card = await screen.findByTestId('recommendation-card')

    await user.click(within(card).getByRole('button', { name: '保存并存储' }))

    await waitFor(() => {
      expect(saveAndStoreDailyRecommendations).toHaveBeenCalledWith(['rec-1'])
    })
  })

  it('refreshes data manually and requests a filtered kind from page one', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByTestId('recommendation-card')

    await user.click(screen.getByRole('button', { name: '手动刷新' }))
    await waitFor(() => expect(refreshDailyRecommendations).toHaveBeenCalledTimes(1))

    await user.click(screen.getByRole('button', { name: /今日首种\s*2/ }))
    await waitFor(() => {
      expect(fetchDailyRecommendations).toHaveBeenCalledWith(
        expect.objectContaining({ kind: 'today_first', page: 1, limit: 24 }),
      )
    })
  })

  it('applies batch save and store actions only to checked cards', async () => {
    const user = userEvent.setup()
    vi.mocked(fetchDailyRecommendations).mockResolvedValue({
      ...listResponse(),
      rows: [
        row,
        {
          ...row,
          id: 'rec-2',
          source_key: 'https://javdb.com/v/xyz222',
          source_url: 'https://javdb.com/v/xyz222',
          code: 'XYZ-002',
          title: 'XYZ-002 第二部',
        },
      ],
      total: 2,
      all_total: 2,
    } as never)
    renderPage()
    await screen.findAllByTestId('recommendation-card')

    expect(screen.queryByText('一键保存本页')).not.toBeInTheDocument()
    expect(screen.queryByText('一键保存并存储本页')).not.toBeInTheDocument()
    const batch = screen.getByRole('group', { name: '批量操作' })
    expect(within(batch).getByRole('button', { name: '保存' })).toBeDisabled()
    expect(within(batch).getByRole('button', { name: '保存并存储' })).toBeDisabled()

    await user.click(screen.getByRole('checkbox', { name: '选择 ABC-001' }))
    await user.click(within(batch).getByRole('button', { name: '保存' }))
    await waitFor(() => {
      expect(saveDailyRecommendations).toHaveBeenCalledWith(['rec-1'])
    })

    await user.click(screen.getByRole('checkbox', { name: '选择 XYZ-002' }))
    await user.click(within(batch).getByRole('button', { name: '保存并存储' }))
    await waitFor(() => {
      expect(saveAndStoreDailyRecommendations).toHaveBeenCalledWith(['rec-2'])
    })
  })

  it('uses the shared blurred image treatment for covers', async () => {
    renderPage()

    const image = await screen.findByAltText('ABC-001')
    expect(image.className).toMatch(/blurred/)
  })

  it('queues a crawler magnet refresh for a saved new-type recommendation', async () => {
    const user = userEvent.setup()
    vi.mocked(fetchDailyRecommendations).mockResolvedValue(
      listResponse({
        saved: true,
        movie_id: 'movie-1',
        labels: ['today_new'],
      } as never) as never,
    )
    renderPage()
    const card = await screen.findByTestId('recommendation-card')

    expect(within(card).queryByRole('button', { name: '已保存' })).not.toBeInTheDocument()
    const updateButton = within(card).getByRole('button', { name: '更新磁链' })
    expect(updateButton).toBeEnabled()
    await user.click(updateButton)

    await waitFor(() => {
      expect(refreshDailyRecommendationMagnets).toHaveBeenCalledWith(['rec-1'])
      expect(saveDailyRecommendations).not.toHaveBeenCalled()
      expect(navigate).toHaveBeenCalledWith({ to: '/crawler/runs/$id', params: { id: 'run-1' } })
    })
  })

  it('queues selected saved new recommendations together instead of synchronously saving them', async () => {
    const user = userEvent.setup()
    vi.mocked(fetchDailyRecommendations).mockResolvedValue({
      ...listResponse(),
      rows: [
        { ...row, saved: true, movie_id: 'movie-1' },
        { ...row, id: 'rec-2', code: 'ABC-002', saved: true, movie_id: 'movie-2' },
      ],
      total: 2, all_total: 2,
    } as never)
    renderPage()
    await user.click(await screen.findByRole('checkbox', { name: '选择 ABC-001' }))
    await user.click(screen.getByRole('checkbox', { name: '选择 ABC-002' }))
    await user.click(within(screen.getByRole('group', { name: '批量操作' })).getByRole('button', { name: '保存' }))
    await waitFor(() => {
      expect(refreshDailyRecommendationMagnets).toHaveBeenCalledWith(['rec-1', 'rec-2'])
      expect(saveDailyRecommendations).not.toHaveBeenCalled()
    })
  })

  it('keeps a saved first-type recommendation as a disabled saved button', async () => {
    vi.mocked(fetchDailyRecommendations).mockResolvedValue(
      listResponse({
        saved: true,
        movie_id: 'movie-1',
        labels: ['today_first'],
      } as never) as never,
    )
    renderPage()
    const card = await screen.findByTestId('recommendation-card')

    expect(within(card).getByRole('button', { name: '已保存' })).toBeDisabled()
    expect(within(card).queryByRole('button', { name: '更新磁链' })).not.toBeInTheDocument()
  })
})
