import { useMemo, useState } from 'react'
import { SyncOutlined } from '@ant-design/icons'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, App, Button, Empty, Pagination, Select, Space, Spin, Typography } from 'antd'
import {
  saveAndStoreDailyRecommendations,
  saveDailyRecommendations,
  refreshDailyRecommendationMagnets,
} from '@/api/content/dailyRecommendations'
import {
  fetchRankingRecommendations,
  refreshRankingRecommendations,
  type RankingCategory,
  type RankingPeriod,
  type RankingRecommendation,
  type RankingRecommendationListParams,
  type RankingRecommendationRefreshParams,
  type RankingTab,
} from '@/api/content/dailyRecommendations/rankings'
import { queryKeys } from '@/api/queryKeys'
import {
  RANKING_CATEGORY_OPTIONS,
  RANKING_PERIOD_OPTIONS,
  RANKING_TAB_META,
  formatRefreshTime,
} from '../constants'
import { RecommendationCard } from './RecommendationCard'
import styles from '../DailyRecommendationPage.module.less'

type CardAction = 'save' | 'store'
type BatchAction = 'save' | 'store'

const CURRENT_YEAR = new Date().getFullYear()
const TOP250_YEARS = Array.from(
  { length: CURRENT_YEAR - 2008 + 1 },
  (_, index) => CURRENT_YEAR - index,
)
const TOP250_FILTER_OPTIONS = [
  { value: 'all', label: '全部' },
  ...TOP250_YEARS.map((year) => ({ value: year, label: String(year) })),
]

interface RankingRecommendationTabProps {
  tab: RankingTab
}

export function RankingRecommendationTab({ tab }: RankingRecommendationTabProps) {
  const meta = RANKING_TAB_META[tab]
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [period, setPeriod] = useState<RankingPeriod>('daily')
  const [category, setCategory] = useState<RankingCategory>('censored')
  const [year, setYear] = useState<number | undefined>(undefined)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(24)
  const [refreshing, setRefreshing] = useState(false)
  const [batchAction, setBatchAction] = useState<BatchAction | null>(null)
  const [cardAction, setCardAction] = useState<{ id: string; action: CardAction } | null>(null)
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  const params = useMemo<RankingRecommendationListParams>(() => {
    const next: RankingRecommendationListParams = { tab, page, limit: pageSize }
    if (tab !== 'top250') next.period = period
    if (tab === 'ranking') next.category = category
    if (tab === 'top250' && year !== undefined) next.year = year
    return next
  }, [category, page, pageSize, period, tab, year])

  const refreshParams = useMemo<RankingRecommendationRefreshParams>(() => {
    const next: RankingRecommendationRefreshParams = { tab }
    if (tab !== 'top250') next.period = period
    if (tab === 'ranking') next.category = category
    if (tab === 'top250' && year !== undefined) next.year = year
    return next
  }, [category, period, tab, year])

  const query = useQuery({
    queryKey: queryKeys.dailyRecommendations.rankingList(params),
    queryFn: () => fetchRankingRecommendations(params),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })

  const rows = query.data?.rows ?? []
  const selectedRows = useMemo(
    () => rows.filter((row) => selectedIds.includes(row.id)),
    [rows, selectedIds],
  )
  const selectedRowIds = useMemo(
    () => selectedRows.map((row) => row.id),
    [selectedRows],
  )

  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['dailyRecommendations'] }),
      queryClient.invalidateQueries({ queryKey: ['movies'] }),
      queryClient.invalidateQueries({ queryKey: ['storageTasks'] }),
    ])
  }

  const resetViewState = () => {
    setPage(1)
    setSelectedIds([])
  }

  const handlePeriodChange = (nextPeriod: RankingPeriod) => {
    if (nextPeriod === period) return
    setPeriod(nextPeriod)
    resetViewState()
  }

  const handleCategoryChange = (nextCategory: RankingCategory) => {
    if (nextCategory === category) return
    setCategory(nextCategory)
    resetViewState()
  }

  const handleYearChange = (value: string | number) => {
    setYear(value === 'all' ? undefined : Number(value))
    resetViewState()
  }

  const handleSelect = (id: string, selected: boolean) => {
    setSelectedIds((previous) => {
      if (selected) {
        return previous.includes(id) ? previous : [...previous, id]
      }
      return previous.filter((selectedId) => selectedId !== id)
    })
  }

  const handleRefresh = async () => {
    setRefreshing(true)
    try {
      const result = await refreshRankingRecommendations(refreshParams)
      message.success(
        `刷新完成：${result.count} 条，共抓取 ${result.pages_fetched} 页`,
      )
      await invalidate()
    } catch {
      // The request layer reports the error.
    } finally {
      setRefreshing(false)
    }
  }

  const queueUpdates = async (ids: string[]) => {
    await refreshDailyRecommendationMagnets(ids)
    await queryClient.invalidateQueries({ queryKey: queryKeys.crawlerRuns.all() })
    message.success('磁力更新运行记录已创建')
  }

  const saveOne = async (row: RankingRecommendation) => {
    setCardAction({ id: row.id, action: 'save' })
    try {
      if (row.saved) await queueUpdates([row.id])
      else {
        await saveDailyRecommendations([row.id])
        message.success(`已保存 ${row.code || row.title}`)
      }
      await invalidate()
    } catch {
      // The request layer reports the error.
    } finally {
      setCardAction(null)
    }
  }

  const storeOne = async (row: RankingRecommendation) => {
    setCardAction({ id: row.id, action: 'store' })
    try {
      const result = await saveAndStoreDailyRecommendations([row.id])
      message.success(
        result.storage_task?.id
          ? `已保存并创建存储任务 ${result.storage_task.id}`
          : '已保存并创建存储任务',
      )
      await invalidate()
    } catch {
      // The request layer reports the error.
    } finally {
      setCardAction(null)
    }
  }

  const runSelectedBatch = async (action: BatchAction) => {
    if (selectedRowIds.length === 0) {
      message.warning('请先勾选要保存的条目')
      return
    }
    setBatchAction(action)
    const ids = selectedRowIds
    try {
      if (action === 'save') {
        const saveIds = selectedRows.filter(row => !row.saved).map(row => row.id)
        const updateIds = selectedRows.filter(row => row.saved).map(row => row.id)
        if (saveIds.length) {
          const result = await saveDailyRecommendations(saveIds)
          message.success(`已保存 ${result.movie_ids.length} 条`)
        }
        if (updateIds.length) await queueUpdates(updateIds)
      } else {
        const result = await saveAndStoreDailyRecommendations(ids)
        const taskId = result.storage_task?.id
        message.success(taskId ? `已创建存储任务 ${taskId}` : '已保存并创建存储任务')
      }
      setSelectedIds([])
      await invalidate()
    } catch {
      // The request layer reports the error.
    } finally {
      setBatchAction(null)
    }
  }

  const handlePageChange = (nextPage: number, nextPageSize: number) => {
    if (nextPageSize !== pageSize) {
      setPageSize(nextPageSize)
      resetViewState()
      return
    }
    setPage(nextPage)
    setSelectedIds([])
  }

  return (
    <div className={styles.tabPane}>
      <div className={styles.header}>
        <div>
          <Typography.Title level={3} className={styles.heading}>
            {meta.title}
          </Typography.Title>
          <Typography.Text type="secondary">{meta.description}</Typography.Text>
        </div>
        <Space wrap>
          <span className={styles.refreshTime}>
            上次刷新：{formatRefreshTime(query.data?.last_refreshed_at)}
          </span>
          <Button
            icon={<SyncOutlined />}
            loading={refreshing}
            aria-label={`${meta.label}手动刷新`}
            onClick={() => void handleRefresh()}
          >
            手动刷新
          </Button>
        </Space>
      </div>

      <div className={styles.toolbar}>
        <Space wrap className={styles.rankingFilters} size={12}>
          {tab !== 'top250' && (
            <div role="group" aria-label="榜单周期" className={styles.filterGroup}>
              {RANKING_PERIOD_OPTIONS.map((option) => (
                <Button
                  key={option.value}
                  size="small"
                  autoInsertSpace={false}
                  type={period === option.value ? 'primary' : 'default'}
                  onClick={() => handlePeriodChange(option.value)}
                >
                  {option.label}
                </Button>
              ))}
            </div>
          )}
          {tab === 'ranking' && (
            <div role="group" aria-label="影片类型" className={styles.filterGroup}>
              {RANKING_CATEGORY_OPTIONS.map((option) => (
                <Button
                  key={option.value}
                  size="small"
                  autoInsertSpace={false}
                  type={category === option.value ? 'primary' : 'default'}
                  onClick={() => handleCategoryChange(option.value)}
                >
                  {option.label}
                </Button>
              ))}
            </div>
          )}
          {tab === 'top250' && (
            <Space size={8} className={styles.yearFilter}>
              <Typography.Text type="secondary">年份</Typography.Text>
              <Select
                aria-label="TOP250 年份筛选"
                value={year ?? 'all'}
                options={TOP250_FILTER_OPTIONS}
                virtual={false}
                className={styles.yearSelect}
                onChange={handleYearChange}
              />
            </Space>
          )}
        </Space>

        <div className={styles.toolbarActions}>
          <span className={styles.selectionCount}>已选 {selectedRowIds.length} 项</span>
          <div role="group" aria-label="批量操作" className={styles.batchButtons}>
            <Space wrap>
              <Button
                autoInsertSpace={false}
                loading={batchAction === 'save'}
                disabled={batchAction !== null || selectedRowIds.length === 0}
                onClick={() => void runSelectedBatch('save')}
              >
                保存
              </Button>
              <Button
                type="primary"
                loading={batchAction === 'store'}
                disabled={batchAction !== null || selectedRowIds.length === 0}
                onClick={() => void runSelectedBatch('store')}
              >
                保存并存储
              </Button>
            </Space>
          </div>
        </div>
      </div>

      {query.isError && (
        <Alert
          type="error"
          showIcon
          title={`${meta.title}加载失败`}
          description="请检查 JavDB Cookie 的登录与访问权限，或稍后重试。"
          action={(
            <Button size="small" onClick={() => void query.refetch()}>
              重试
            </Button>
          )}
        />
      )}

      <Spin spinning={query.isFetching && (!query.data || query.isPlaceholderData)}>
        {rows.length > 0 ? (
          <div className={styles.grid}>
            {rows.map((row) => (
              <RecommendationCard
                key={row.id}
                row={row}
                selected={selectedIds.includes(row.id)}
                busyAction={cardAction?.id === row.id ? cardAction.action : null}
                disabled={batchAction !== null || (cardAction !== null && cardAction.id !== row.id)}
                onSelect={handleSelect}
                onSave={(item) => void saveOne(item as RankingRecommendation)}
                onStore={(item) => void storeOne(item as RankingRecommendation)}
              />
            ))}
          </div>
        ) : !query.isLoading ? (
          <div className={styles.empty}>
            <Empty
              description={`暂无${meta.label}数据，点击手动刷新获取 JavDB ${meta.label}`}
            />
          </div>
        ) : null}
      </Spin>

      {query.data && query.data.total > 0 && (
        <div className={styles.pagination}>
          <Pagination
            current={page}
            pageSize={pageSize}
            total={query.data.total}
            pageSizeOptions={[12, 24, 48, 96]}
            showSizeChanger
            showTotal={(total) => `共 ${total} 条`}
            onChange={handlePageChange}
          />
        </div>
      )}
    </div>
  )
}
