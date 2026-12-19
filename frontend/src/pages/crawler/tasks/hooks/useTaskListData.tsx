import { useCallback, useEffect, useMemo, type SetStateAction } from 'react'
import { Modal, Select, Typography, message } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  deleteCrawlTask,
  getCrawlTasks,
  updateCrawlTask,
} from '@/api/crawler/crawlTask'
import type {
  CrawlTask,
  DeleteMode,
} from '@/api/crawler/crawlTask/types'
import { restartCrawlerRun, runCrawlTask, stopCrawlerRun } from '@/api/crawler/crawlerRun'
import type { CrawlMode } from '@/api/crawler/crawlerRun/types'
import { queryKeys } from '@/api/queryKeys'
import { invalidateCrawlerRunLists } from '@/api/queryInvalidation'
import { useSessionListState } from '@/hooks/useSessionListState'
import { useCrawlerRuntimeStore } from '@/stores/useCrawlerRuntimeStore'
import { useTaskListQueryStore } from '../useTaskListQueryStore'
import styles from '../TaskPages.module.less'

const deleteModeOptions: Array<{ value: DeleteMode; label: string }> = [
  { value: 'task_only', label: '仅删除任务' },
  { value: 'task_and_movies', label: '删除任务和关联影片' },
  { value: 'task_movies_and_cloud', label: '删除任务、关联影片和云存储' },
]

const TASK_LIST_STATE_CACHE_KEY = 'media-forge:crawler-task-list-state'

function queuedSnapshot(taskId: string, runId: string | null) {
  const now = new Date().toISOString()
  return {
    task_id: taskId,
    runtime_status: 'queued' as const,
    latest_run_id: runId,
    state_updated_at: now,
    last_run_at: now,
  }
}

export function useTaskListData() {
  const queryClient = useQueryClient()

  const keyword = useTaskListQueryStore((state) => state.keyword)
  const normalizedKeyword = keyword.trim()
  const libraryId = useTaskListQueryStore((state) => state.libraryId)
  const searchKey = libraryId ? JSON.stringify([normalizedKeyword, libraryId]) : normalizedKeyword
  const [pagination, setPagination] = useSessionListState(TASK_LIST_STATE_CACHE_KEY, {
    current: 1,
    pageSize: 20,
    searchKey,
  })
  const current = pagination.searchKey === searchKey ? pagination.current : 1
  const pageSize = pagination.pageSize
  const setCurrent = useCallback((value: SetStateAction<number>) => {
    setPagination((previous) => {
      const previousCurrent = previous.searchKey === searchKey ? previous.current : 1
      const nextCurrent = typeof value === 'function' ? value(previousCurrent) : value
      return { ...previous, current: nextCurrent, searchKey }
    })
  }, [searchKey, setPagination])
  const setPageSize = useCallback((value: SetStateAction<number>) => {
    setPagination((previous) => {
      const previousCurrent = previous.searchKey === searchKey ? previous.current : 1
      const nextPageSize = typeof value === 'function' ? value(previous.pageSize) : value
      return { current: previousCurrent, pageSize: nextPageSize, searchKey }
    })
  }, [searchKey, setPagination])

  useEffect(() => {
    if (pagination.searchKey !== searchKey) {
      setPagination((previous) => ({ ...previous, current: 1, searchKey }))
    }
  }, [pagination.searchKey, searchKey, setPagination])
  const listParams = useMemo(
    () => ({
      page: current,
      size: pageSize,
      ...(normalizedKeyword ? { keyword: normalizedKeyword } : {}),
      ...(libraryId ? { jellyfin_library_id: libraryId } : {}),
    }),
    [current, normalizedKeyword, pageSize, libraryId],
  )

  const listQuery = useQuery({
    queryKey: queryKeys.crawlerTasks.list(listParams),
    queryFn: () => getCrawlTasks(listParams),
    placeholderData: (previousData) => previousData,
  })

  const tasks = listQuery.data?.rows ?? []
  const total = listQuery.data?.total ?? 0
  const loading = listQuery.isLoading

  const runtimeByTaskId = useCrawlerRuntimeStore((state) => state.taskRuntimeById)
  const taskSnapshotReady = useCrawlerRuntimeStore((state) => state.taskSnapshotReady)

  const refreshList = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.crawlerTasks.list(listParams) })
  }, [queryClient, listParams])

  const handleRunSubmitted = useCallback(() => {
    void invalidateCrawlerRunLists(queryClient)
  }, [queryClient])

  const handleDelete = useCallback(
    (task: CrawlTask) => {
      let selectedMode: DeleteMode = 'task_only'

      Modal.confirm({
        title: '确认删除',
        content: (
          <div>
            <p>确定删除任务「{task.name}」？</p>
            <div className={styles.deleteModeRow}>
              <Typography.Text className={styles.deleteModeLabel}>删除模式</Typography.Text>
              <Select<DeleteMode>
                aria-label="删除模式"
                defaultValue="task_only"
                options={deleteModeOptions}
                onChange={(value) => {
                  selectedMode = value
                }}
                style={{ width: '100%' }}
              />
            </div>
            <Typography.Text type="danger" className={styles.deleteWarning}>
              删除任务和关联影片将永久删除该任务独占的影片数据，且不可撤销。
            </Typography.Text>
          </div>
        ),
        okText: '删除',
        okType: 'danger',
        cancelText: '取消',
        width: 500,
        onOk: async () => {
          const result = await deleteCrawlTask(task.id, selectedMode)
          const movieMsg =
            selectedMode !== 'task_only' ? `，已删除 ${result?.deleted_movies ?? 0} 部关联影片` : ''
          const cloudMsg =
            selectedMode === 'task_movies_and_cloud'
              ? `，已删除 ${result?.cloud_deleted_folders?.length ?? 0} 个云存储文件夹`
              : ''
          message.success(`删除成功${movieMsg}${cloudMsg}`)
          refreshList()
        },
      })
    },
    [refreshList],
  )

  const handleToggleSkip = useCallback(
    async (task: CrawlTask) => {
      await updateCrawlTask(task.id, { is_skip: !task.is_skip })
      message.success(task.is_skip ? '任务已启用' : '任务已禁用')
      refreshList()
    },
    [refreshList],
  )

  const handleRun = useCallback(
    async (task: CrawlTask, mode: CrawlMode) => {
      try {
        const result = await runCrawlTask(task.id, mode)
        useCrawlerRuntimeStore
          .getState()
          .upsertTaskRuntime(queuedSnapshot(task.id, result.run_id ?? null))
        message.success(`已提交${mode === 'incremental' ? '增量' : '全量'}爬取任务`)
        handleRunSubmitted()
      } catch {
        message.error('启动爬取任务失败')
      }
    },
    [handleRunSubmitted],
  )

  const handleStop = useCallback(
    async (task: CrawlTask) => {
      const runtime = runtimeByTaskId[task.id]
      if (!runtime?.latest_run_id) return
      try {
        await stopCrawlerRun(runtime.latest_run_id)
        message.success('已停止运行')
        refreshList()
      } catch (error) {
        const msg = error instanceof Error ? error.message : '停止失败'
        message.error(msg)
      }
    },
    [refreshList, runtimeByTaskId],
  )

  const handleRestart = useCallback(
    async (task: CrawlTask) => {
      const runtime = runtimeByTaskId[task.id]
      if (!runtime?.latest_run_id) return
      try {
        await restartCrawlerRun(runtime.latest_run_id)
        message.success('已重启运行')
        refreshList()
      } catch (error) {
        const msg = error instanceof Error ? error.message : '重启失败'
        message.error(msg)
      }
    },
    [refreshList, runtimeByTaskId],
  )

  return {
    current,
    pageSize,
    total,
    setCurrent,
    setPageSize,
    handleDelete,
    handleRestart,
    handleRun,
    handleRunSubmitted,
    handleStop,
    handleToggleSkip,
    loading,
    refreshList,
    runtimeByTaskId,
    taskSnapshotReady,
    libraryOptions: listQuery.data?.jellyfin_library_options ?? [],
    tasks,
  }
}
