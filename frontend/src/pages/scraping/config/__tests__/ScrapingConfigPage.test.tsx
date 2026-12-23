import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useJellyfinRefreshStore } from '@/stores/useJellyfinRefreshStore'
import { App as AntApp } from 'antd'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ScrapingConfigPage from '../ScrapingConfigPage'
import {
  getScrapingConfig,
  listMetatubeProviders,
  listScrapingDirectories,
  runScrapingScan,
  runScrapingStrm,
  updateScrapingConfig,
} from '@/api/scraping/scrapingConfig'
import {
  getJellyfinWatchStatus,
  listJellyfinLibraries,
  refreshJellyfinLibraries,
  syncJellyfinWatch,
  testJellyfinConnection,
} from '@/api/jellyfin'

vi.mock('@tanstack/react-router', () => ({ useNavigate: () => vi.fn() }))
vi.mock('@/api/scraping/linkage', () => ({ listLinkageJobs: vi.fn().mockResolvedValue({ rows: [], total: 0 }), retryLinkageJob: vi.fn() }))

vi.mock('@/api/jellyfin', () => ({
  getJellyfinWatchStatus: vi.fn(),
  listJellyfinLibraries: vi.fn(),
  refreshJellyfinLibraries: vi.fn(),
  syncJellyfinWatch: vi.fn(),
  testJellyfinConnection: vi.fn(),
}))

vi.mock('@/api/scraping/scrapingConfig', () => ({
  getScrapingConfig: vi.fn(),
  updateScrapingConfig: vi.fn(),
  runScrapingStrm: vi.fn(),
  runScrapingScan: vi.fn(),
  listScrapingDirectories: vi.fn(),
  listMetatubeProviders: vi.fn(),
}))

const savedConfig = {
  base_url: 'https://example.com',
  api_key: '************1234',
  api_key_configured: true,
  directory_id: 4,
  trigger_delay_seconds: 30,
  scrape_root: '/mnt/media',
  media_root: '/media',
  metadata_sources: ['metatube:JavBus', 'metatube:FANZA'],
  metatube_url: 'http://127.0.0.1:2048',
  metatube_token: '',
  metatube_token_configured: false,
  jellyfin_base_url: 'http://jellyfin:8096',
  jellyfin_api_key: '************5678',
  jellyfin_api_key_configured: true,
  jellyfin_auto_refresh_enabled: false,
  jellyfin_delete_media_root: '',
  jellyfin_delete_webhook_enabled: false,
  jellyfin_delete_webhook_secret: '',
  jellyfin_delete_webhook_secret_configured: false,
  jellyfin_watch_sync_enabled: false,
  jellyfin_watch_sync_schedule_type: 'daily' as const,
  jellyfin_watch_sync_time_of_day: '03:00',
  jellyfin_watch_sync_weekdays: [],
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}><AntApp>
      <ScrapingConfigPage />
    </AntApp></QueryClientProvider>,
  )
}

describe('ScrapingConfigPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(getScrapingConfig).mockResolvedValue(savedConfig)
    vi.mocked(listMetatubeProviders).mockResolvedValue(['FANZA', 'JavBus', 'MGS'])
    vi.mocked(updateScrapingConfig).mockResolvedValue(savedConfig)
    vi.mocked(runScrapingStrm).mockResolvedValue({
      success: true,
      status_code: 200,
      message: 'HTTP 200',
    })
    vi.mocked(runScrapingScan).mockResolvedValue({
      folders_scanned: 0,
      folders_with_strm: 0,
      scraped_folders: 0,
      not_scraped_folders: 0,
      matched_movies: 0,
      updated_movies: 0,
      unmatched_folders: [],
      duration_ms: 0,
    })
    vi.mocked(listScrapingDirectories).mockResolvedValue({
      path: '/mnt/media',
      parent: '/mnt',
      entries: [{ name: 'Movies', path: '/mnt/media/Movies' }],
      roots: [{ name: '/mnt', path: '/mnt' }],
      truncated: false,
    })
    vi.mocked(listJellyfinLibraries).mockResolvedValue([{ Name: '日本', ItemId: 'lib-1', Locations: ['/media'] }])
    vi.mocked(getJellyfinWatchStatus).mockResolvedValue({ status: 'success', last_success_at: '2026-10-30T09:20:00', last_attempt_at: '2026-10-30T09:20:00', last_error: null })
    vi.mocked(testJellyfinConnection).mockResolvedValue({ library_count: 1, root_user_id: 'root-id' })
    vi.mocked(refreshJellyfinLibraries).mockResolvedValue({ libraries: [{ library_id: 'lib-1', name: '日本', accepted: true, error: null }], membership: { total_count: 1, matched_count: 1, ambiguous_count: 0, synced_at: '2026-10-30T09:20:00' } })
    vi.mocked(syncJellyfinWatch).mockResolvedValue({ total_count: 1, matched_count: 1, ambiguous_count: 0, synced_at: '2026-10-30T09:20:00' })
  })

  it('loads the saved config', async () => {
    renderPage()

    expect(await screen.findByDisplayValue('https://example.com')).toBeInTheDocument()
    expect(screen.getByText('已配置: ************1234')).toBeInTheDocument()
    expect(screen.queryByText(/直连/)).not.toBeInTheDocument()
  })

  it('shows Jellyfin settings and discovered library paths in scraping config', async () => {
    renderPage()
    expect(await screen.findByLabelText('Jellyfin 服务地址')).toHaveValue('http://jellyfin:8096')
    expect(screen.getByText('Jellyfin API Key 已配置: ************5678')).toBeInTheDocument()
    expect(await screen.findByText('/media')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '刷新影视库' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '同步观看状态' })).toBeInTheDocument()
  })

  it('saves Jellyfin settings before manually refreshing libraries', async () => {
    const revision = useJellyfinRefreshStore.getState().revision
    renderPage()
    await screen.findByLabelText('Jellyfin 服务地址')
    fireEvent.click(screen.getByRole('button', { name: '刷新影视库' }))
    await waitFor(() => expect(refreshJellyfinLibraries).toHaveBeenCalledOnce())
    await waitFor(() => expect(useJellyfinRefreshStore.getState().revision).toBe(revision + 1))
    expect(syncJellyfinWatch).not.toHaveBeenCalled()
    expect(vi.mocked(updateScrapingConfig).mock.invocationCallOrder[0]).toBeLessThan(
      vi.mocked(refreshJellyfinLibraries).mock.invocationCallOrder[0],
    )
    expect(vi.mocked(updateScrapingConfig).mock.calls[0][0]).toMatchObject({
      jellyfin_base_url: 'http://jellyfin:8096',
      jellyfin_auto_refresh_enabled: false,
      jellyfin_delete_webhook_enabled: false,
      jellyfin_watch_sync_schedule_type: 'daily',
    })
    expect(vi.mocked(updateScrapingConfig).mock.calls[0][0]).not.toHaveProperty('jellyfin_api_key')
  })

  it('does not send an untouched api key when saving', async () => {
    renderPage()
    const baseUrl = await screen.findByLabelText('服务地址')
    fireEvent.change(baseUrl, { target: { value: 'https://new.example.com' } })

    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))

    await waitFor(() => expect(updateScrapingConfig).toHaveBeenCalled())
    const payload = vi.mocked(updateScrapingConfig).mock.calls[0][0]
    expect(payload.base_url).toBe('https://new.example.com')
    expect(payload).not.toHaveProperty('api_key')
  })

  it('saves before running the manual trigger', async () => {
    renderPage()
    await screen.findByDisplayValue('https://example.com')

    fireEvent.click(screen.getByRole('button', { name: '立即生成' }))

    await waitFor(() => expect(runScrapingStrm).toHaveBeenCalled())
    expect(vi.mocked(updateScrapingConfig).mock.invocationCallOrder[0]).toBeLessThan(
      vi.mocked(runScrapingStrm).mock.invocationCallOrder[0],
    )
  })

  it('shows the local scraping directory without exposing the cloud mapping root', async () => {
    renderPage()
    expect(await screen.findByDisplayValue('/mnt/media')).toBeInTheDocument()
    expect(screen.queryByLabelText('媒体库根路径（云端）')).not.toBeInTheDocument()
    expect(screen.queryByDisplayValue('/media')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    await waitFor(() => expect(updateScrapingConfig).toHaveBeenCalled())
    expect(vi.mocked(updateScrapingConfig).mock.calls[0][0]).not.toHaveProperty('media_root')
  })

  it('selects the scraping folder through the folder picker', async () => {
    vi.mocked(listScrapingDirectories).mockImplementation(async (path) => ({
      path: path ?? '/mnt',
      parent:
        path === '/mnt/media'
          ? '/mnt'
          : path === '/mnt/media/Movies'
            ? '/mnt/media'
            : null,
      entries: path === '/mnt/media' ? [{ name: 'Movies', path: '/mnt/media/Movies' }] : [],
      roots: [{ name: '/mnt', path: '/mnt' }],
      truncated: false,
    }))
    renderPage()
    await screen.findByDisplayValue('/mnt/media')

    fireEvent.click(screen.getByRole('button', { name: '选择文件夹' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Movies' }))

    await waitFor(() =>
      expect(listScrapingDirectories).toHaveBeenLastCalledWith('/mnt/media/Movies', false),
    )
    const confirm = await screen.findByRole('button', { name: /选择当前文件夹/ })
    await waitFor(() => expect(confirm).toHaveAccessibleName('选择当前文件夹'))
    fireEvent.click(confirm)

    expect(await screen.findByDisplayValue('/mnt/media/Movies')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    await waitFor(() => expect(updateScrapingConfig).toHaveBeenCalled())
    expect(vi.mocked(updateScrapingConfig).mock.calls[0][0].scrape_root).toBe('/mnt/media/Movies')
  })

  it('saves reordered metadata sources', async () => {
    renderPage()
    await screen.findByDisplayValue('/mnt/media')
    fireEvent.click(await screen.findByRole('button', { name: '下移 JavBus（MetaTube）' }))
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    await waitFor(() => expect(updateScrapingConfig).toHaveBeenCalled())
    const payload = vi.mocked(updateScrapingConfig).mock.calls[0][0]
    expect(payload.metadata_sources).toEqual(['metatube:FANZA', 'metatube:JavBus'])
  })

  it('enables a MetaTube source as a third ordered source', async () => {
    renderPage()
    await screen.findByDisplayValue('/mnt/media')
    fireEvent.click(await screen.findByRole('switch', { name: '启用 MGS（MetaTube）' }))
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    await waitFor(() => expect(updateScrapingConfig).toHaveBeenCalled())
    expect(vi.mocked(updateScrapingConfig).mock.calls[0][0].metadata_sources).toEqual(['metatube:JavBus', 'metatube:FANZA', 'metatube:MGS'])
  })

  it('runs a scan and shows the summary', async () => {
    vi.mocked(runScrapingScan).mockResolvedValue({
      folders_scanned: 10,
      folders_with_strm: 4,
      scraped_folders: 3,
      not_scraped_folders: 1,
      matched_movies: 3,
      updated_movies: 3,
      unmatched_folders: [],
      duration_ms: 12,
    })
    renderPage()
    await screen.findByDisplayValue('/mnt/media')
    fireEvent.click(screen.getByRole('button', { name: '扫描目录' }))
    expect(await screen.findByText(/已刮削 3/)).toBeInTheDocument()
  })
  it('offers Jellyfin deletion webhook configuration without enabling it by default', async () => {
    renderPage()
    await waitFor(() => expect(getScrapingConfig).toHaveBeenCalled())
    expect(await screen.findByRole('switch', { name: 'Jellyfin 删除联动' })).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Jellyfin 删除联动' })).not.toBeChecked()
    expect(screen.getByText(/X-Jellyfin-Webhook-Secret/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '生成 Webhook 密钥' }))
    fireEvent.click(screen.getByRole('switch', { name: 'Jellyfin 删除联动' }))
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    await waitFor(() => expect(updateScrapingConfig).toHaveBeenCalled())
    expect(vi.mocked(updateScrapingConfig).mock.calls[0][0]).toMatchObject({
      jellyfin_delete_webhook_enabled: true,
      jellyfin_delete_webhook_secret: expect.stringMatching(/^[0-9a-f]{64}$/),
    })
  })

})
