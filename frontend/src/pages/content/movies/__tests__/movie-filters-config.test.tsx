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

    expect(await screen.findByText('本地元数据筛选')).toBeInTheDocument()
    expect(screen.getByText('磁力类型筛选')).toBeInTheDocument()
    expect(screen.getByText('影视库筛选')).toBeInTheDocument()
    const storage = screen.getByText('存储状态筛选')
    const scraping = screen.getByText('本地元数据筛选')
    const watch = screen.getByText('Jellyfin 观看状态筛选')
    expect(storage.compareDocumentPosition(scraping) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(scraping.compareDocumentPosition(watch) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByPlaceholderText('最近观看结束').compareDocumentPosition(storage) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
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

  it('groups storage, scraping and watching status in default order', () => {
    const keys = sortMovieFilterConfigItems(MOVIE_FILTER_CONFIG_ITEMS, {}).map((item) => item.key)
    const statusIndex = keys.indexOf('storageStatus')
    expect(keys.slice(statusIndex, statusIndex + 3)).toEqual([
      'storageStatus', 'scrapingStatus', 'jellyfinWatchStatus',
    ])
  })

  it('exposes drag handles, keeps sorting pinned and saves a keyboard drag reorder', async () => {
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
          magnetType: { visible: false, order: 102, defaultValue: 'chinese_sub' },
          actors: { visible: true, order: 200 },
        }}
      />,
      { wrapper },
    )

    const items = await screen.findAllByTestId(/^filter-config-item-/)
    expect(items.at(-1)?.getAttribute('data-filter-key')).toBe('sortBy')
    const sorting = screen.getByTestId('filter-config-item-sortBy')
    expect(within(sorting).queryByRole('button', { name: /拖动/ })).not.toBeInTheDocument()
    expect(screen.queryAllByRole('button', { name: /上移|下移/ })).toHaveLength(0)
    for (const key of ['scrapingStatus', 'jellyfinWatchStatus', 'magnetType']) {
      const item = screen.getByTestId(`filter-config-item-${key}`)
      expect(within(item).getByRole('button', { name: /拖动/ })).toBeEnabled()
    }

    // jsdom has no layout. Provide each rendered row's measured vertical
    // rectangle so dnd-kit's real keyboard sensor can find its neighbours.
    const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView')
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() })
    const originalRect = HTMLElement.prototype.getBoundingClientRect
    const rects = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const row = this.closest('[data-filter-key]')
      if (row) {
        const index = screen.getAllByTestId(/^filter-config-item-/).indexOf(row as HTMLElement)
        return new DOMRect(0, index * 48, 320, 48)
      }
      return originalRect.call(this)
    })
    try {
      const handle = within(screen.getByTestId('filter-config-item-magnetType')).getByRole('button', { name: /拖动/ })
      handle.focus()
      fireEvent.keyDown(handle, { key: ' ', code: 'Space' })
      await waitFor(() => expect(handle).toHaveAttribute('aria-pressed', 'true'))
      fireEvent.keyDown(document, { key: 'ArrowUp', code: 'ArrowUp' })
      fireEvent.keyDown(document, { key: ' ', code: 'Space' })
      await waitFor(() => {
        const reordered = screen.getAllByTestId(/^filter-config-item-/).map((row) => row.getAttribute('data-filter-key'))
        expect(reordered.indexOf('magnetType')).toBeLessThan(reordered.indexOf('jellyfinWatchStatus'))
      })
    } finally {
      rects.mockRestore()
      if (originalScroll) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', originalScroll)
      else Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView')
    }
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    const saved = onSave.mock.calls[0][0]
    expect(saved.sortBy.order).toBe(MOVIE_FILTER_CONFIG_ITEMS.length - 1)
    expect(saved.magnetType.order).toBeLessThan(saved.jellyfinWatchStatus.order)
    expect(saved.magnetType).toMatchObject({ visible: false, defaultValue: 'chinese_sub' })
    expect(updateMovieFilterConfig).toHaveBeenCalledWith(saved)
  })

  it('moves a filter multiple positions with the pointer drag handle', async () => {
    const onSave = vi.fn()
    render(<FilterConfigDrawer open onClose={vi.fn()} onSave={onSave} config={{}} />, { wrapper })
    const itemRows = () => screen.getAllByTestId(/^filter-config-item-/)
    const storage = screen.getByTestId('filter-config-item-storageStatus')
    const handle = within(storage).getByRole('button', { name: /拖动/ })
    const originalRect = HTMLElement.prototype.getBoundingClientRect
    const rects = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const row = this.closest('[data-filter-key]')
      if (row) return new DOMRect(0, itemRows().indexOf(row as HTMLElement) * 48, 320, 48)
      return originalRect.call(this)
    })
    const pointer = (target: Node, type: string, y: number) => {
      const event = new MouseEvent(type, { bubbles: true, cancelable: true, button: 0, clientX: 15, clientY: y })
      Object.defineProperty(event, 'isPrimary', { value: true })
      fireEvent(target, event)
    }
    try {
      const start = itemRows().indexOf(storage) * 48 + 24
      const destination = itemRows().indexOf(screen.getByTestId('filter-config-item-ratingMin')) * 48 + 24
      pointer(handle, 'pointerdown', start)
      pointer(document, 'pointermove', start - 10)
      await waitFor(() => expect(handle).toHaveAttribute('aria-pressed', 'true'))
      pointer(document, 'pointermove', destination)
      pointer(document, 'pointerup', destination)
      await waitFor(() => {
        expect(itemRows().indexOf(screen.getByTestId('filter-config-item-storageStatus')))
          .toBeLessThan(itemRows().indexOf(screen.getByTestId('filter-config-item-ratingMin')))
      })
    } finally {
      rects.mockRestore()
    }
    // PointerSensor releases its click-capture listener after 50 ms.
    await new Promise((resolve) => setTimeout(resolve, 60))
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    const saved = onSave.mock.calls[0][0]
    expect(saved.storageStatus.order).toBeLessThan(saved.ratingMin.order)
    expect(saved.sortBy.order).toBe(MOVIE_FILTER_CONFIG_ITEMS.length - 1)
  })

})
