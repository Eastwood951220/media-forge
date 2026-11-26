import {useCallback, useEffect, useMemo, useRef, useState, type SetStateAction} from 'react'
import {DeleteOutlined, EyeOutlined, ReloadOutlined, StopOutlined} from '@ant-design/icons'
import {useNavigate} from '@tanstack/react-router'
import {Button, Card, message, Popconfirm, Progress, Space, Table, Tag} from 'antd'
import type {ColumnsType} from 'antd/es/table'
import {useQuery, useQueryClient} from '@tanstack/react-query'
import {clearCrawlerRuns, deleteCrawlerRun, getCrawlerRuns, restartCrawlerRun, stopCrawlerRun} from '@/api/crawler/crawlerRun'
import type {CrawlRun, CrawlRunStatus, RunListResponse, RunTaskSummary} from '@/api/crawler/crawlerRun/types'
import {queryKeys} from '@/api/queryKeys'
import {invalidateCrawlerTaskLists} from '@/api/queryInvalidation'
import {StatusTag} from '@/components/common'
import ResponsiveActions, {type ResponsiveAction} from '@/components/ResponsiveActions'
import {useSessionListState} from '@/hooks/useSessionListState'
import {useCrawlerRuntimeStore} from '@/stores/useCrawlerRuntimeStore'
import {subscribeRealtime} from '@/realtime/eventSourceClient'
import {useRouteActivationRefresh} from '@/hooks/useRouteActivationRefresh'
import styles from './RunListPage.module.less'

const statusLabels: Record<string, { text: string; color: string }> = {
  queued: { text: '排队中', color: 'default' },
  running: { text: '运行中', color: 'processing' },
  completed: { text: '已完成', color: 'success' },
  failed: { text: '失败', color: 'error' },
  stopped: { text: '已停止', color: 'warning' },
}

const PAGE_SIZE_OPTIONS = ['10', '20', '50']
const CRAWLER_PROGRESS_COLUMN_WIDTH = 340
const CRAWLER_RUN_TABLE_SCROLL_X = 1120
const RUN_LIST_STATE_CACHE_KEY = 'media-forge:crawler-run-list-state'

const runScopeColors: Record<string, string> = {
  task_full: 'default',
  task_url_subset: 'cyan',
  temporary_detail: 'orange',
}

function emptyRunTaskSummary(): RunTaskSummary {
  return {
    total: 0,
    pending_crawl: 0,
    crawling: 0,
    saved: 0,
    skipped: 0,
    crawl_failed: 0,
    save_failed: 0,
    completed: 0,
    waiting: 0,
    failed: 0,
  }
}

function getRunProgressPercent(summary: RunTaskSummary) {
  if (!summary.total) return 0
  const finished = summary.completed + summary.failed
  return Math.min(100, Math.round((finished / summary.total) * 100))
}

function getRunProgressStatus(run: CrawlRun, summary: RunTaskSummary): 'exception' | undefined {
  if (run.status === 'failed' && summary.completed === 0) return 'exception'
  return undefined
}

function RunListPage() {
  const [clearing, setClearing] = useState(false)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [listState, setListState] = useSessionListState(RUN_LIST_STATE_CACHE_KEY, {
    current: 1,
    pageSize: 20,
  })
  const current = listState.current
  const pageSize = listState.pageSize
  const setCurrent = useCallback((value: SetStateAction<number>) => {
    setListState((previous) => ({
      ...previous,
      current: typeof value === 'function' ? value(previous.current) : value,
    }))
  }, [setListState])
  const setPageSize = useCallback((value: SetStateAction<number>) => {
    setListState((previous) => ({
      ...previous,
      pageSize: typeof value === 'function' ? value(previous.pageSize) : value,
    }))
  }, [setListState])

  const listParams = useMemo(() => ({ page: current, size: pageSize }), [current, pageSize])
  const listQuery = useQuery({
    queryKey: queryKeys.crawlerRuns.list(listParams),
    queryFn: () => getCrawlerRuns(listParams),
    placeholderData: (previousData) => previousData,
  })

  const runRuntimeById = useCrawlerRuntimeStore((state) => state.runRuntimeById)
  const hydrateRunRuntime = useCrawlerRuntimeStore((state) => state.hydrateRunRuntime)
  const upsertRunRuntime = useCrawlerRuntimeStore((state) => state.upsertRunRuntime)
  const removeRunRuntime = useCrawlerRuntimeStore((state) => state.removeRunRuntime)
  const connectionStatus = useCrawlerRuntimeStore((state) => state.connectionStatus)
  const markResyncRequired = useCrawlerRuntimeStore((state) => state.markResyncRequired)

  // Hydrate baseline run runtimes from REST data (only for rows not yet in store)
  useEffect(() => {
    const rows = listQuery.data?.rows ?? []
    if (rows.length === 0) return
    const entries: Array<[string, import('@/realtime/types').CrawlRunRuntime]> = []
    for (const run of rows) {
      if (!runRuntimeById[run.id]) {
        entries.push([
          run.id,
          {
            run_id: run.id,
            status: run.status,
            error: null,
            started_at: null,
            finished_at: null,
            state_updated_at: run.created_at,
          },
        ])
      }
    }
    if (entries.length > 0) {
      hydrateRunRuntime(Object.fromEntries(entries))
    }
  }, [listQuery.data?.rows, hydrateRunRuntime, runRuntimeById])

  // Overlay store status onto REST rows
  const runs = useMemo(
    () =>
      (listQuery.data?.rows ?? []).map((run) => ({
        ...run,
        status: (runRuntimeById[run.id]?.status ?? run.status) as CrawlRunStatus,
        error: runRuntimeById[run.id]?.error ?? run.error,
      })),
    [listQuery.data?.rows, runRuntimeById],
  )

  const total = listQuery.data?.total ?? 0
  const loading = listQuery.isFetching
  const realtimeReady = connectionStatus === 'connected'

  const refreshRuns = useCallback((throwOnError = false) => {
    return queryClient.invalidateQueries(
      { queryKey: queryKeys.crawlerRuns.list(listParams) },
      { throwOnError },
    )
  }, [listParams, queryClient])

  // Realtime subscription for individual run status updates
  // Coalescing refresh: if a run_id is unknown in the current REST rows, schedule
  // a single debounced list refresh instead of refetching on every event.
  const refreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(() => {
    const unsubscribe = subscribeRealtime<import('@/realtime/types').CrawlerRunStatusUpdatedPayload>(
      'crawler.run.status.updated',
      (event) => {
        const runId = event.payload.run_id
        // Only schedule refresh for unknown run IDs
        if (!runRuntimeById[runId] && !listQuery.data?.rows.find((r) => r.id === runId)) {
          if (!refreshTimerRef.current) {
            refreshTimerRef.current = setTimeout(() => {
              refreshTimerRef.current = null
              void refreshRuns()
            }, 500)
          }
        }
        upsertRunRuntime(event.payload)
      },
    )
    return () => {
      unsubscribe()
      if (refreshTimerRef.current) {
        clearTimeout(refreshTimerRef.current)
        refreshTimerRef.current = null
      }
    }
  }, [upsertRunRuntime, runRuntimeById, listQuery.data?.rows, refreshRuns])

  // Realtime subscription for resync — refresh the list once so cleared store is rehydrated
  useEffect(() => {
    return subscribeRealtime('system.resync_required', () => {
      markResyncRequired('run-list')
      void refreshRuns()
    })
  }, [markResyncRequired, refreshRuns])

  useRouteActivationRefresh(refreshRuns)

  const handleStop = useCallback(async (run: CrawlRun) => {
    try {
      await stopCrawlerRun(run.id)
      await message.success('已停止运行')
    } catch {
      await message.error('停止失败')
    }
  }, [])

  const handleRestart = useCallback(async (run: CrawlRun) => {
    try {
      await restartCrawlerRun(run.id)
      await message.success('已重启运行')
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '重启失败'
      await message.error(msg)
    }
  }, [])

  const handleDelete = useCallback(async (run: CrawlRun) => {
    try {
      await deleteCrawlerRun(run.id)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '删除失败'
      await message.error(msg)
      return
    }

    const nextPage = runs.length === 1 && current > 1 ? current - 1 : current
    try {
      await refreshRuns(true)
    } catch {
      await message.warning('运行记录已删除，但列表刷新失败，请手动刷新')
      return
    }

    removeRunRuntime(run.id)
    await invalidateCrawlerTaskLists(queryClient)
    if (nextPage !== current) {
      setCurrent(nextPage)
    }
    await message.success('已删除运行记录')
  }, [current, queryClient, refreshRuns, removeRunRuntime, runs.length, setCurrent])

  const handleClear = useCallback(async () => {
    setClearing(true)
    const cachedRunIds = Object.keys(useCrawlerRuntimeStore.getState().runRuntimeById)
    let cleanupWarning: string | null | undefined
    try {
      const result = await clearCrawlerRuns()
      cleanupWarning = result.cleanup_warning
      await queryClient.cancelQueries({ queryKey: queryKeys.crawlerRuns.all() })
    } catch (err: unknown) {
      void message.error(err instanceof Error ? err.message : '清空失败')
      setClearing(false)
      return
    }

    // Clear every cached page so navigating back cannot restore deleted rows.
    queryClient.setQueriesData<RunListResponse>({ queryKey: queryKeys.crawlerRuns.all() }, (previous) => (
      previous ? { ...previous, rows: [], total: 0, has_more: false } : previous
    ))
    cachedRunIds.forEach(removeRunRuntime)
    setCurrent(1)
    try {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.crawlerRuns.all() }, { throwOnError: true }),
        invalidateCrawlerTaskLists(queryClient),
      ])
      if (cleanupWarning) {
        void message.warning(cleanupWarning)
      } else {
        void message.success('已清空运行记录')
      }
    } catch {
      void message.warning('运行记录已清空，但列表刷新失败，请手动刷新')
    } finally {
      setClearing(false)
    }
  }, [queryClient, removeRunRuntime, setCurrent])

  const columns: ColumnsType<CrawlRun> = [
    {
      title: '任务名称',
      dataIndex: 'task_name',
      key: 'task_name',
      render: (name: string, record) => (
        <div className={styles.runTaskNameLine} data-testid="run-task-name-line">
          <span className={styles.runTaskName}>{name}</span>
          <Tag
            className={styles.runScopeTag}
            color={runScopeColors[record.run_scope || ''] || 'default'}
          >
            {record.run_scope_label || '全部任务'}
          </Tag>
        </div>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (status: string) => (
        <StatusTag
          status={status}
          labels={statusLabels}
          className={status === 'running' ? styles.statusRunning : undefined}
        />
      ),
    },
    {
      title: '模式',
      dataIndex: 'crawl_mode',
      key: 'crawl_mode',
      width: 100,
      render: (mode: string) => {
        const modeLabels: Record<string, { text: string; color: string }> = {
          incremental: { text: '增量', color: 'blue' },
          full: { text: '全量', color: 'purple' },
          temporary: { text: '临时', color: 'orange' },
          magnet_refresh: { text: '更新', color: 'cyan' },
        }
        const { text, color } = modeLabels[mode] || { text: mode, color: 'default' }
        return <Tag color={color}>{text}</Tag>
      },
    },
    {
      title: '爬虫进度',
      key: 'progress',
      width: CRAWLER_PROGRESS_COLUMN_WIDTH,
      render: (_, record) => {
        const summary = record.summary ?? emptyRunTaskSummary()
        return (
          <div className={styles.runProgressCell}>
            {summary.total > 0 && (
              <Progress
                percent={getRunProgressPercent(summary)}
                size="small"
                status={getRunProgressStatus(record, summary)}
              />
            )}
            <div className={styles.runProgressMeta}>
              <span>总 {summary.total}</span>
              <span>成功 {summary.completed}</span>
              <span className={summary.failed > 0 ? styles.runProgressErrorMeta : undefined}>
                失败 {summary.failed}
              </span>
              <span>跳过 {summary.skipped}</span>
            </div>
          </div>
        )
      },
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 180,
      render: (time: string) => (
        <span style={{ color: 'var(--text-secondary, #6b7280)', fontSize: 13 }}>
          {new Date(time).toLocaleString()}
        </span>
      ),
    },
    {
      title: '操作',
      key: 'actions',
      fixed: 'right',
      width: 220,
      render: (_, record) => {
        const actions: ResponsiveAction[] = [
          {
            key: 'detail',
            label: '详情',
            type: 'primary',
            icon: <EyeOutlined />,
            onClick: () => void navigate({ to: `/crawler/runs/${record.id}` }),
          },
          ...((record.status === 'queued' || record.status === 'running')
            ? [{
                key: 'stop',
                label: '停止',
                danger: true,
                icon: <StopOutlined />,
                onClick: () => void handleStop(record),
              }]
            : []),
          ...((record.status === 'stopped' || record.status === 'failed')
            ? [{
                key: 'restart',
                label: '重启',
                type: 'primary' as const,
                icon: <ReloadOutlined />,
                onClick: () => void handleRestart(record),
              }]
            : []),
          ...(record.status !== 'queued' && record.status !== 'running'
            ? [{
                key: 'delete',
                label: '删除',
                danger: true,
                icon: <DeleteOutlined />,
                confirm: {
                  title: '删除运行记录',
                  description: '仅删除运行记录和子任务记录，不会删除影片数据。',
                  okText: '确定',
                  cancelText: '取消',
                },
                onClick: () => void handleDelete(record),
              }]
            : []),
        ]

        return <ResponsiveActions actions={actions} />
      },
    },
  ]

  return (
    <Card
      className={styles.runListCard}
      title="运行记录"
      extra={(
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => void refreshRuns()}>
            刷新
          </Button>
          <Popconfirm
            title="清空运行记录"
            description="确定清空所有运行记录、子任务和日志？不会删除影片或任务配置；排队中或运行中的任务需先停止。"
            okText="确定"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={handleClear}
          >
            <Button danger icon={<DeleteOutlined />} loading={clearing} disabled={total === 0}>
              清空
            </Button>
          </Popconfirm>
        </Space>
      )}
    >
      <Table
        rowKey="id"
        columns={columns}
        dataSource={runs}
        loading={loading}
        scroll={{ x: CRAWLER_RUN_TABLE_SCROLL_X }}
        pagination={{
          current,
          total,
          pageSize,
          pageSizeOptions: PAGE_SIZE_OPTIONS,
          showSizeChanger: true,
          showTotal: (count) => (realtimeReady ? `共 ${count} 条` : '同步中'),
          onChange: (page, size) => {
            setCurrent(page)
            setPageSize(size)
          },
        }}
      />
    </Card>
  )
}

export default RunListPage
