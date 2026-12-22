export const queryKeys = {
  sehuatang: {
    history: (filters: Record<string, unknown>, scope: string = 'initial') =>
      ['sehuatang', scope, 'history', filters] as const,
    accounts: (scope: string = 'initial') => ['sehuatang', scope, 'accounts'] as const,
    actions: (id: string, filters: Record<string, unknown>, scope: string = 'initial') =>
      ['sehuatang', scope, id, 'actions', filters] as const,
    status: (id: string) => ['sehuatang', id, 'status'] as const,
  },
  dashboard: {
    overview: () => ['dashboard', 'overview'] as const,
  },
  crawlerAgent: {
    all: () => ['crawlerAgent'] as const,
    status: () => ['crawlerAgent', 'status'] as const,
    events: (params: Record<string, unknown> = {}) => ['crawlerAgent', 'events', params] as const,
  },
  crawlerRunAgent: {
    all: (runId: string) => ['crawlerRunAgent', runId] as const,
    workItems: (runId: string) => ['crawlerRunAgent', runId, 'workItems'] as const,
    events: (runId: string, params: Record<string, unknown> = {}) =>
      ['crawlerRunAgent', runId, 'events', params] as const,
  },
  crawlerRuns: {
    all: () => ['crawlerRuns'] as const,
    list: (params: { page: number; size: number; task_id?: string; status?: string }) =>
      ['crawlerRuns', params] as const,
  },
  crawlerSchedules: {
    all: () => ['crawlerSchedules'] as const,
    list: (params: { page: number; size: number }) => ['crawlerSchedules', params] as const,
    runs: (scheduleId: string, params: { page: number; size: number }) =>
      ['crawlerSchedules', scheduleId, 'runs', params] as const,
  },
  crawlerTasks: {
    all: () => ['crawlerTasks'] as const,
    list: (params: { page: number; size: number; keyword?: string; jellyfin_library_id?: string }) =>
      ['crawlerTasks', params] as const,
  },
  movies: {
    list: (params: Record<string, unknown>) => ['movies', params] as const,
  },
  dailyRecommendations: {
    all: () => ['dailyRecommendations'] as const,
    list: (params: object) => ['dailyRecommendations', 'list', params] as const,
    rankingList: (params: object) =>
      ['dailyRecommendations', 'rankings', params] as const,
    refreshSchedules: () => ['dailyRecommendations', 'refreshSchedules'] as const,
  },
  actresses: {
    all: () => ['actresses'] as const,
    list: (params: Record<string, unknown>) => ['actresses', 'list', params] as const,
    detail: (id: string) => ['actresses', 'detail', id] as const,
    tags: () => ['actresses', 'tags'] as const,
  },
  backup: {
    config: () => ['backup', 'config'] as const,
    files: () => ['backup', 'files'] as const,
    job: (jobId: string) => ['backup', 'jobs', jobId] as const,
  },
  scrapingTasks: {
    all: () => ['scrapingTasks'] as const,
    list: (params: { page: number; size: number; status?: string }) =>
      ['scrapingTasks', 'list', params] as const,
    detail: (id: string) => ['scrapingTasks', 'detail', id] as const,
  },
  storageTasks: {
    list: (params: { page: number; size: number; status?: string; keyword?: string }) =>
      ['storageTasks', params] as const,
    count: (params: { status?: string; keyword?: string }) =>
      ['storageTasks', 'count', params] as const,
    subtasks: (mainTaskId: string, params: { page?: number; limit?: number }) =>
      ['storageSubtasks', mainTaskId, params] as const,
  },
} as const
