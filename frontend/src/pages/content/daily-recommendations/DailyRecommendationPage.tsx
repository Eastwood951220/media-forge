import { useMemo, useState } from 'react'
import { SettingOutlined, SyncOutlined } from '@ant-design/icons'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, App, Button, Empty, Input, Pagination, Space, Spin, Switch, Tabs, Typography } from 'antd'
import {
  fetchDailyRecommendations,
  refreshDailyRecommendations,
  refreshDailyRecommendationMagnets,
  saveAndStoreDailyRecommendations,
  saveDailyRecommendations,
  type DailyRecommendation,
  type DailyRecommendationKind,
  type DailyRecommendationListParams,
} from '@/api/content/dailyRecommendations'
import type { RankingTab } from '@/api/content/dailyRecommendations/rankings'
import { queryKeys } from '@/api/queryKeys'
import {
  DAILY_RECOMMENDATION_KINDS,
  EMPTY_COUNTS,
  KIND_LABELS,
  formatRefreshTime,
  isMagnetUpdateRecommendation,
} from './constants'
import { RecommendationCard } from './components/RecommendationCard'
import { RefreshScheduleConfigModal } from './components/RefreshScheduleConfigModal'
import { RankingRecommendationTab } from './components/RankingRecommendationTab'
import styles from './DailyRecommendationPage.module.less'

type CardAction = 'save' | 'store'
type BatchAction = 'save' | 'store'

function DailyRecommendationFeed() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [kind, setKind] = useState<DailyRecommendationKind | undefined>(undefined)
  const [keyword, setKeyword] = useState('')
  const [hasChineseSub, setHasChineseSub] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(24)
  const [refreshing, setRefreshing] = useState(false)
  const [batchAction, setBatchAction] = useState<BatchAction | null>(null)
  const [cardAction, setCardAction] = useState<{ id: string; action: CardAction } | null>(null)
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  const params = useMemo<DailyRecommendationListParams>(() => {
    const next: DailyRecommendationListParams = { page, limit: pageSize }
    if (kind) next.kind = kind
    if (keyword) next.keyword = keyword
    return next
  }, [kind, keyword, page, pageSize])

  const query = useQuery({
    queryKey: queryKeys.dailyRecommendations.list(params),
    queryFn: () => fetchDailyRecommendations(params),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })

  const listData = hasChineseSub ? query.data?.subtitle_view : query.data
  const rows = listData?.rows ?? []
  const counts = listData?.counts ?? EMPTY_COUNTS
  const allTotal = listData?.all_total ?? listData?.total ?? 0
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

  const handleKindChange = (nextKind?: DailyRecommendationKind) => {
    setKind(nextKind)
    setPage(1)
    setSelectedIds([])
  }

  const handleSearch = (value: string) => {
    setKeyword(value.trim())
    setPage(1)
    setSelectedIds([])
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
      const result = await refreshDailyRecommendations()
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

  const queueMagnetUpdates = async (items: DailyRecommendation[]) => {
    await refreshDailyRecommendationMagnets(items.map((item) => item.id))
    await queryClient.invalidateQueries({ queryKey: queryKeys.crawlerRuns.all() })
    message.success('磁力更新运行记录已创建，完成后再推送')
  }

  const saveOne = async (row: DailyRecommendation) => {
    const updateMagnets = isMagnetUpdateRecommendation(row)
    setCardAction({ id: row.id, action: 'save' })
    try {
      if (updateMagnets) {
        await queueMagnetUpdates([row])
      } else {
        await saveDailyRecommendations([row.id])
        message.success(`已保存 ${row.code || row.title}`)
        await invalidate()
      }
    } catch {
      // The request layer reports the error.
    } finally {
      setCardAction(null)
    }
  }

  const storeOne = async (row: DailyRecommendation) => {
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
        const updateRows = selectedRows.filter(isMagnetUpdateRecommendation)
        const saveRows = selectedRows.filter((row) => !isMagnetUpdateRecommendation(row))
        if (saveRows.length) {
          const result = await saveDailyRecommendations(saveRows.map((row) => row.id))
          message.success(`已保存 ${result.movie_ids.length} 条`)
        }
        if (updateRows.length) await queueMagnetUpdates(updateRows)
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
      setPage(1)
      setSelectedIds([])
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
            每日推荐
          </Typography.Title>
          <Typography.Text type="secondary">
            自动同步 JavDB 首页的今日、昨日新种和首种，同时展示已保留的前日推荐，最多保留 3 天数据。
          </Typography.Text>
        </div>
        <Space wrap>
          <span className={styles.refreshTime}>
            上次刷新：{formatRefreshTime(query.data?.last_refreshed_at)}
          </span>
          <Button
            icon={<SyncOutlined />}
            loading={refreshing}
            aria-label="手动刷新"
            onClick={() => void handleRefresh()}
          >
            手动刷新
          </Button>
        </Space>
      </div>

      <div className={styles.toolbar}>
        <Space wrap className={styles.kindFilters}>
          <Button
            type={kind === undefined ? 'primary' : 'default'}
            onClick={() => handleKindChange(undefined)}
          >
            全部<span className={styles.kindCount}>{allTotal}</span>
          </Button>
          {DAILY_RECOMMENDATION_KINDS.map((option) => (
            <Button
              key={option}
              type={kind === option ? 'primary' : 'default'}
              onClick={() => handleKindChange(option)}
            >
              {KIND_LABELS[option]}
              <span className={styles.kindCount}>{counts[option] ?? 0}</span>
            </Button>
          ))}
        </Space>

        <div className={styles.toolbarActions}>
          <Space size={6}>
            <Switch
              aria-label="中文字幕"
              checked={hasChineseSub}
              onChange={(checked) => {
                setHasChineseSub(checked)
                setPage(1)
                setSelectedIds([])
              }}
            />
            <Typography.Text>中文字幕</Typography.Text>
          </Space>
          <Input.Search
            allowClear
            placeholder="搜索番号或标题"
            aria-label="搜索番号或标题"
            onSearch={handleSearch}
            onChange={(event) => {
              if (!event.target.value) {
                setKeyword('')
                setPage(1)
                setSelectedIds([])
              }
            }}
            className={styles.searchInput}
          />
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
          title="每日推荐加载失败"
          description="请检查网络连接后重试。"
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
                onSave={(item) => void saveOne(item)}
                onStore={(item) => void storeOne(item)}
              />
            ))}
          </div>
        ) : !query.isLoading ? (
          <div className={styles.empty}>
            <Empty description={hasChineseSub ? "暂无含中字磁链的推荐" : "暂无每日推荐数据，点击手动刷新获取 JavDB 首页推荐"} />
          </div>
        ) : null}
      </Spin>

      {listData && listData.total > 0 && (
        <div className={styles.pagination}>
          <Pagination
            current={page}
            pageSize={pageSize}
            total={listData.total}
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

type ModuleTab = 'daily' | RankingTab

function DailyRecommendationPage() {
  const [activeTab, setActiveTab] = useState<ModuleTab>('daily')
  const [scheduleConfigOpen, setScheduleConfigOpen] = useState(false)

  return (
    <div className={styles.page}>
      <Tabs
        className={styles.moduleTabs}
        activeKey={activeTab}
        onChange={(key) => setActiveTab(key as ModuleTab)}
        tabBarExtraContent={{
          right: (
            <Button
              icon={<SettingOutlined />}
              aria-label="定时刷新配置"
              onClick={() => setScheduleConfigOpen(true)}
            >
              定时刷新配置
            </Button>
          ),
        }}
        items={[
          {
            key: 'daily',
            label: '每日推荐',
            children: <DailyRecommendationFeed />,
          },
          {
            key: 'playback',
            label: '热播',
            children: <RankingRecommendationTab tab="playback" />,
          },
          {
            key: 'top250',
            label: 'TOP250',
            children: <RankingRecommendationTab tab="top250" />,
          },
          {
            key: 'ranking',
            label: '排行',
            children: <RankingRecommendationTab tab="ranking" />,
          },
        ]}
      />
      <RefreshScheduleConfigModal
        open={scheduleConfigOpen}
        onClose={() => setScheduleConfigOpen(false)}
      />
    </div>
  )
}

export default DailyRecommendationPage
