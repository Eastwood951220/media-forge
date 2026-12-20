import { App } from 'antd'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react'
import type { PropsWithChildren } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchFilters, updateMovieFilterConfig } from '@/api/movie'
import { getTaskDict } from '@/api/crawler/crawlTask'
import FilterConfigDrawer from '../components/FilterConfigDrawer'
import MovieFilterBar from '../components/MovieFilterBar'
import { useMovieFilters } from '../hooks/useMovieFilters'
import { MOVIE_FILTER_CONFIG_ITEMS, sortMovieFilterConfigItems } from '../constants'

vi.mock('@/api/jellyfin', () => ({ listJellyfinLibrarySnapshot: vi.fn(async () => [{ id: 'library-1', name: '测试影视库' }]) }))

vi.mock('@/api/movie', () => ({
  fetchFilters: vi.fn(),
  updateMovieFilterConfig: vi.fn(),
}))

vi.mock('@/api/crawler/crawlTask', () => ({
  getTaskDict: vi.fn(),
}))

function wrapper({ children }: PropsWithChildren) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return (
    <QueryClientProvider client={client}>
      <App>{children}</App>
    </QueryClientProvider>
  )
}

describe('movie filter configuration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(getTaskDict).mockResolvedValue([])
    vi.mocked(fetchFilters).mockResolvedValue([])
    vi.mocked(updateMovieFilterConfig).mockResolvedValue({ filters: {} } as never)
  })

  it('applies configured default values to initial movie query params', async () => {
    const { result } = renderHook(
      () => useMovieFilters({
        filterConfig: {
          storageStatus: { visible: true, order: 10, defaultValue: 'stored' },
          scrapingStatus: { visible: true, order: 11, defaultValue: 'not_scraped' },
          jellyfinLibraryId: { visible: true, order: 27, defaultValue: 'library-1' },
          ratingMin: { visible: true, order: 11, defaultValue: 4 },
          actors: { visible: true, order: 0, defaultValue: 'Alice,Bob' },
        },
      }),
      { wrapper },
    )

    await waitFor(() => expect(result.current.optionsLoaded).toBe(true))
    await waitFor(() => expect(result.current.requestParams).toEqual(expect.objectContaining({
      storage_status: 'stored',
      scraping_status: 'not_scraped',
      jellyfin_library_id: 'library-1',
      rating_min: 4,
      actors: 'Alice,Bob',
    })))
  })

  it('shows configured movie storage status defaults with matching option labels', async () => {
    render(
      <FilterConfigDrawer
        open
        onClose={vi.fn()}
        onSave={vi.fn()}
        config={{ storageStatus: { visible: true, order: 10, defaultValue: 'stored' }, jellyfinLibraryId: { visible: true, order: 27, defaultValue: 'library-1' } }}
      />,
      { wrapper },
    )

    expect(await screen.findByText('已存储')).toBeInTheDocument()
    expect(await screen.findByText('测试影视库')).toBeInTheDocument()
    expect(screen.queryByText('缺失')).not.toBeInTheDocument()
  })

  it('offers a scraping status selector in the movie filter bar', async () => {
    function Harness() {
      const filters = useMovieFilters({ filterConfig: {} })
      return <MovieFilterBar
        filters={filters}
        sort={{ sortBy: 'created_at', sortOrder: -1, onChange: vi.fn() }}
        filterConfig={{}}
        onSearch={vi.fn()}
        onReset={vi.fn()}
      />
    }

    render(<Harness />, { wrapper })

    expect(await screen.findByText('刮削状态筛选')).toBeInTheDocument()
    expect(screen.getByText('磁力类型筛选')).toBeInTheDocument()
    expect(screen.getByText('影视库筛选')).toBeInTheDocument()
  })

  it('pins only the sorting control last while respecting the three filter orders', () => {
    const sorted = sortMovieFilterConfigItems(MOVIE_FILTER_CONFIG_ITEMS, {
      sortBy: { visible: true, order: -100 },
      actors: { visible: true, order: 100 },
      scrapingStatus: { visible: true, order: -3 },
      jellyfinWatchStatus: { visible: true, order: -2 },
      magnetType: { visible: true, order: -1 },
    })

    expect(sorted.slice(0, 3).map((item) => item.key)).toEqual([
      'scrapingStatus', 'jellyfinWatchStatus', 'magnetType',
    ])
    expect(sorted.at(-1)?.key).toBe('sortBy')
  })

  it('disables moving sorting only and preserves reordered filters when saving', async () => {
    const onSave = vi.fn()
    render(
      <FilterConfigDrawer
        open
        onClose={vi.fn()}
        onSave={onSave}
        config={{
          sortBy: { visible: true, order: -100 },
          scrapingStatus: { visible: true, order: 100 },
          jellyfinWatchStatus: { visible: true, order: 101 },
          magnetType: { visible: true, order: 102 },
          actors: { visible: true, order: 200 },
        }}
      />,
      { wrapper },
    )

    const items = await screen.findAllByTestId(/^filter-config-item-/)
    expect(items.at(-1)?.getAttribute('data-filter-key')).toBe('sortBy')
    const sorting = screen.getByTestId('filter-config-item-sortBy')
    expect(within(sorting).getByRole('button', { name: /上移/ })).toBeDisabled()
    expect(within(sorting).getByRole('button', { name: /下移/ })).toBeDisabled()
    for (const key of ['scrapingStatus', 'jellyfinWatchStatus', 'magnetType']) {
      const item = screen.getByTestId(`filter-config-item-${key}`)
      expect(within(item).getByRole('button', { name: /上移/ })).toBeEnabled()
      expect(within(item).getByRole('button', { name: /下移/ })).toBeEnabled()
    }

    fireEvent.click(within(screen.getByTestId('filter-config-item-magnetType')).getByRole('button', { name: /上移/ }))
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    const saved = onSave.mock.calls[0][0]
    expect(saved.sortBy.order).toBe(MOVIE_FILTER_CONFIG_ITEMS.length - 1)
    expect(saved.magnetType.order).toBeLessThan(saved.jellyfinWatchStatus.order)
  })
})
