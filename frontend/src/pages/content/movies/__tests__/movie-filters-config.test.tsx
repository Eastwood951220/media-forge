import { App } from 'antd'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, renderHook, screen, waitFor, within } from '@testing-library/react'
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

  it('pins scraped, watch, and magnet type filters to the end of sorted config', () => {
    const sorted = sortMovieFilterConfigItems(MOVIE_FILTER_CONFIG_ITEMS, {
      actors: { visible: true, order: 100 },
      scrapingStatus: { visible: true, order: 0 },
      jellyfinWatchStatus: { visible: true, order: 0 },
      magnetType: { visible: true, order: 0 },
    })

    expect(sorted.slice(-3).map((item) => item.key)).toEqual([
      'scrapingStatus',
      'jellyfinWatchStatus',
      'magnetType',
    ])
  })

  it('renders pinned status filters last and disables moving them', async () => {
    render(
      <FilterConfigDrawer
        open
        onClose={vi.fn()}
        onSave={vi.fn()}
        config={{
          actors: { visible: true, order: 100 },
          scrapingStatus: { visible: true, order: 0 },
          jellyfinWatchStatus: { visible: true, order: 0 },
          magnetType: { visible: true, order: 0 },
        }}
      />,
      { wrapper },
    )

    const items = await screen.findAllByTestId(/^filter-config-item-/)
    expect(items.map((item) => item.getAttribute('data-filter-key')).slice(-3)).toEqual([
      'scrapingStatus',
      'jellyfinWatchStatus',
      'magnetType',
    ])
    const scrapingItem = screen.getByTestId('filter-config-item-scrapingStatus')
    expect(within(scrapingItem).getByRole('button', { name: /上移/ })).toBeDisabled()
    expect(within(scrapingItem).getByRole('button', { name: /下移/ })).toBeDisabled()
  })
})
