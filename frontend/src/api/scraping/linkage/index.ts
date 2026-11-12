import { request } from '@/request'

export interface LinkageJob {
  id: string
  status: 'queued' | 'running' | 'failed' | 'success'
  step: string
  source?: 'storage' | 'manual'
  source_storage_task_id: string | null
  movie_count: number
  scraping_task_ids: string[]
  error_message: string | null
  created_at: string | null
  next_run_at: string | null
  finished_at: string | null
}

export function listLinkageJobs(page: number, size = 10): Promise<{ rows: LinkageJob[]; total: number }> {
  return request.get('/api/scraping/linkage', { page, size }, { showError: false })
}

export function retryLinkageJob(id: string): Promise<LinkageJob> {
  return request.post(`/api/scraping/linkage/${id}/retry`, undefined, { showError: false })
}
