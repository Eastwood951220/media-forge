import { App } from 'antd'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { listLinkageJobs, retryLinkageJob } from '@/api/scraping/linkage'
import LinkageJobsCard from '../components/LinkageJobsCard'

vi.mock('@/api/scraping/linkage', () => ({ listLinkageJobs: vi.fn(), retryLinkageJob: vi.fn() }))
vi.mock('@tanstack/react-router', () => ({ useNavigate: () => vi.fn() }))

function renderCard() {
  const computedStyle = window.getComputedStyle
  vi.spyOn(window, 'getComputedStyle').mockImplementation((element) => computedStyle(element))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><App><LinkageJobsCard /></App></QueryClientProvider>)
}

describe('LinkageJobsCard', () => {
  it('shows failed stage and retries after explaining a possible duplicate STRM request', async () => {
    vi.mocked(listLinkageJobs).mockResolvedValue({ rows: [{
      id: 'one', status: 'failed', step: 'generate_sent', source_storage_task_id: null,
      movie_count: 2, scraping_task_ids: [], error_message: '请求结果不确定',
      created_at: null, next_run_at: null, finished_at: null,
    }], total: 1 })
    vi.mocked(retryLinkageJob).mockResolvedValue({} as never)
    renderCard()
    expect(await screen.findByText('请求结果不确定')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(await screen.findByText(/可能再次触发 STRM/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认重试' }))
    await waitFor(() => expect(retryLinkageJob).toHaveBeenCalledWith('one'))
  })
})
