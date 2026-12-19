import {
  DeleteOutlined,
  EditOutlined,
  EyeOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
  StopOutlined,
  UserOutlined,
  UserAddOutlined,
} from '@ant-design/icons'
import { Button, Checkbox, Dropdown, Empty, Input, Pagination, Popover, Select, Space, Spin, Switch, Tag, Tooltip, Typography } from 'antd'
import type { MenuProps } from 'antd'
import type { CrawlTask, CrawlTaskRuntimeSnapshot, TaskRuntimeStatus, TaskLibraryMembership } from '@/api/crawler/crawlTask/types'
import type { CrawlMode } from '@/api/crawler/crawlerRun/types'
import styles from '../TaskPages.module.less'
import {useNavigate} from "@tanstack/react-router";

type TaskListCardsProps = {
  tasks: CrawlTask[]
  loading: boolean
  total: number
  runtimeByTaskId: Record<string, CrawlTaskRuntimeSnapshot>
  runtimeReady: boolean
  keyword: string
  onKeywordChange: (keyword: string) => void
  libraryId?: string
  libraryOptions?: TaskLibraryMembership[]
  onLibraryChange?: (id?: string) => void
  selectedTaskIds: string[]
  onSelectedTaskIdsChange: (ids: string[]) => void
  onBatchRunClick: () => void
  batchRunLoading: boolean
  onEdit: (task: CrawlTask) => void
  onDelete: (task: CrawlTask) => void
  onToggleSkip: (task: CrawlTask) => void
  onRun: (task: CrawlTask, mode: CrawlMode) => void
  onStop: (task: CrawlTask) => void
  onRestart: (task: CrawlTask) => void
  onUrlRun: (task: CrawlTask) => void
  onViewMovies: (task: CrawlTask) => void
  onFetchActresses: (task: CrawlTask) => void
  fetchingActressTaskId?: string | null
  actressProfileIdByTaskId?: Record<string, string>
  onTemporaryTaskClick: () => void
  onBatchTaskClick: () => void
  current: number
  pageSize: number
  onPageChange: (page: number) => void
  onPageSizeChange: (size: number) => void
}

const runtimeStatusLabels: Record<TaskRuntimeStatus, { text: string; color: string }> = {
  idle: { text: '空闲中', color: 'success' },
  queued: { text: '排队中', color: 'default' },
  running: { text: '运行中', color: 'processing' },
  stopped: { text: '停止中', color: 'warning' },
}

function runtimeStatusTag(runtime?: CrawlTaskRuntimeSnapshot) {
  const status = runtime?.runtime_status ?? 'idle'
  const statusConfig = runtimeStatusLabels[status]
  return <Tag color={statusConfig.color}>{statusConfig.text}</Tag>
}

function formatDateTime(value: string | null) {
  if (!value) return '-'
  return new Date(value).toLocaleString()
}

function getUrlNames(task: CrawlTask) {
  return task.urls
    .map((url) => url.url_name?.trim())
    .filter((name): name is string => Boolean(name))
}

const MAX_VISIBLE_URL_NAMES = 3

function UrlNameTag({ name, className }: { name: string; className?: string }) {
  const tagClassName = className
    ? `${styles.urlNameTag} ${className}`
    : styles.urlNameTag

  return (
    <Tooltip title={name} trigger={['hover', 'focus']}>
      <Tag className={tagClassName} tabIndex={0}>{name}</Tag>
    </Tooltip>
  )
}

function UrlNameTags({ urlNames, title = "全部 URL 名称" }: { urlNames: string[]; title?: string }) {
  if (urlNames.length === 0) {
    return <Typography.Text type="secondary">-</Typography.Text>
  }

  if (urlNames.length <= MAX_VISIBLE_URL_NAMES) {
    return (
      <div className={styles.urlNameList}>
        {urlNames.map((name, index) => (
          <UrlNameTag key={`${name}-${index}`} name={name} />
        ))}
      </div>
    )
  }

  const visibleNames = urlNames.slice(0, MAX_VISIBLE_URL_NAMES)
  const hiddenCount = urlNames.length - MAX_VISIBLE_URL_NAMES

  return (
    <div className={styles.urlNameList}>
      {visibleNames.map((name, index) => (
        <UrlNameTag key={`${name}-${index}`} name={name} />
      ))}
      <Popover
        content={
          <div className={styles.urlNamePopover}>
            {urlNames.map((name, index) => (
              <UrlNameTag
                key={`${name}-${index}`}
                name={name}
                className={styles.urlNamePopoverTag}
              />
            ))}
          </div>
        }
        title={title}
        trigger="hover"
        placement="bottomLeft"
      >
        <Tag className={styles.urlNameMore}>+{hiddenCount}</Tag>
      </Popover>
    </div>
  )
}

const LATEST_RUN_FALLBACK_LABELS: Record<string, string> = {
  completed: '已完成',
  failed: '失败',
  stopped: '已停止',
  queued: '进行中',
  running: '进行中',
  stopping: '进行中',
}

function LatestRunSummary({ task }: { task: CrawlTask }) {
  if (!task.last_run_status && !task.last_run_at) {
    return <Typography.Text type="secondary">-</Typography.Text>
  }
  const failed = task.last_run_failed
  const total = task.last_run_total
  const hasFailures = typeof failed === 'number' && failed > 0
  const status = task.last_run_status ?? ''
  const hasCounts = typeof failed === 'number' && typeof total === 'number'
  // Fall back to truthful terminal/in-flight labels when counts are missing;
  // unknown statuses must never read as a completed run.
  const fallbackLabel = status ? (LATEST_RUN_FALLBACK_LABELS[status] ?? '-') : '-'
  return (
    <Typography.Text
      type={hasFailures || status === 'failed' ? 'warning' : 'secondary'}
      className={styles.taskMetaValue}
    >
      {hasCounts ? `失败 ${failed} / 总 ${total}` : fallbackLabel}
    </Typography.Text>
  )
}

function TaskCard({
  task,
  runtime,
  runtimeReady,
  selectedTaskIds,
  onSelectedTaskIdsChange,
  onEdit,
  onDelete,
  onToggleSkip,
  onRun,
  onStop,
  onRestart,
  onUrlRun,
  onViewMovies,
  onFetchActresses,
  fetchingActressTaskId,
  actressProfileIdByTaskId,
}: {
  task: CrawlTask
  runtime: CrawlTaskRuntimeSnapshot | undefined
  runtimeReady: boolean
  selectedTaskIds: string[]
  onSelectedTaskIdsChange: (ids: string[]) => void
  onEdit: (task: CrawlTask) => void
  onDelete: (task: CrawlTask) => void
  onToggleSkip: (task: CrawlTask) => void
  onRun: (task: CrawlTask, mode: CrawlMode) => void
  onStop: (task: CrawlTask) => void
  onRestart: (task: CrawlTask) => void
  onUrlRun: (task: CrawlTask) => void
  onViewMovies: (task: CrawlTask) => void
  onFetchActresses: (task: CrawlTask) => void
  fetchingActressTaskId?: string | null
  actressProfileIdByTaskId?: Record<string, string>
}) {
  const urlNames = getUrlNames(task)
  const runtimeStatus = runtime?.runtime_status ?? 'idle'
  const isIdle = runtimeStatus === 'idle'
  const canRun = runtimeReady && isIdle && !task.is_skip
  const hasUrls = task.urls.length > 0
  const canUrlRun = runtimeReady && canRun && hasUrls
  const canEditOrDelete = runtimeReady && isIdle
  const canToggle = runtimeReady && isIdle
  const isSelectable = runtimeReady && isIdle && !task.is_skip
  const canStop = runtimeReady && (runtimeStatus === 'queued' || runtimeStatus === 'running') && Boolean(runtime?.latest_run_id)
  const canRestart = runtimeReady && runtimeStatus === 'stopped' && Boolean(runtime?.latest_run_id)
  const hasActorUrl = task.urls.some((url) => url.url_type === 'actors')
  const actressProfileId = actressProfileIdByTaskId?.[task.id]

  const toggleSelected = (checked: boolean) => {
    onSelectedTaskIdsChange(
      checked
        ? [...selectedTaskIds, task.id]
        : selectedTaskIds.filter((id) => id !== task.id),
    )
  }

  const runItems: MenuProps['items'] = [
    { key: 'incremental', label: '增量爬取', icon: <PlayCircleOutlined /> },
    { key: 'full', label: '全量爬取', icon: <PlayCircleOutlined /> },
  ]

  return (
    <article className={task.is_skip ? `${styles.taskCard} ${styles.taskCardDisabled}` : styles.taskCard}>
      <div className={styles.taskCardHead}>
        <Checkbox
          aria-label={`选择 ${task.name}`}
          checked={selectedTaskIds.includes(task.id)}
          disabled={!isSelectable}
          onChange={(event) => toggleSelected(event.target.checked)}
        />
        <Tooltip title={task.name}>
          <Typography.Text strong className={styles.taskCardTitle}>
            {task.name}
          </Typography.Text>
        </Tooltip>
        {runtimeStatusTag(runtime)}
      </div>

      <div className={styles.taskCardBody}>
        <div className={styles.taskMetaRow}>
          <span className={styles.taskMetaLabel}>网盘路径</span>
          <Typography.Text className={styles.taskMetaValue}>{task.storage_location || '-'}</Typography.Text>
        </div>
        <div className={styles.taskMetaRow}>
          <span className={styles.taskMetaLabel}>影视库</span>
          {task.jellyfin_libraries?.length ? (
            <UrlNameTags title="全部影视库" urlNames={task.jellyfin_libraries.map((library) => library.name)} />
          ) : <Typography.Text type="secondary">未匹配</Typography.Text>}
        </div>
        <div className={styles.taskMetaRow}>
          <span className={styles.taskMetaLabel}>URL 名称</span>
          <UrlNameTags urlNames={urlNames} />
        </div>
        <div className={styles.taskMetaRow}>
          <span className={styles.taskMetaLabel}>上次运行</span>
          <LatestRunSummary task={task} />
        </div>
        <div className={styles.taskMetaRow}>
          <span className={styles.taskMetaLabel}>最后爬取时间</span>
          <Typography.Text className={styles.taskMetaValue}>{formatDateTime(runtime?.last_run_at ?? null)}</Typography.Text>
        </div>
        <div className={styles.taskMetaRow}>
          <span className={styles.taskMetaLabel}>状态</span>
          <Space size={8}>
            <Switch
              checked={!task.is_skip}
              onChange={() => onToggleSkip(task)}
              checkedChildren="启用"
              unCheckedChildren="禁用"
              size="small"
              disabled={!canToggle}
            />
          </Space>
        </div>
      </div>

      <div className={styles.taskCardFooter}>
        <div className={styles.taskCardPrimaryActions}>
          {canRun && (
            <Dropdown
              menu={{
                items: runItems,
                onClick: ({ key }) => onRun(task, key as CrawlMode),
              }}
              trigger={['click']}
            >
              <Button type="primary" size="small" icon={<PlayCircleOutlined />}>
                爬取
              </Button>
            </Dropdown>
          )}
          {runtimeReady && (
            <Button
              size="small"
              icon={<PlayCircleOutlined />}
              disabled={!canUrlRun}
              onClick={() => onUrlRun(task)}
            >
              URL 爬取
            </Button>
          )}
          {canStop && (
            <Button size="small" danger icon={<StopOutlined />} onClick={() => onStop(task)}>
              停止
            </Button>
          )}
          {canRestart && (
            <Button size="small" type="primary" icon={<ReloadOutlined />} onClick={() => onRestart(task)}>
              重启
            </Button>
          )}
        </div>
        <div className={styles.taskCardMaintenanceActions}>
          <Tooltip title="查看影片">
            <Button
              aria-label={`查看 ${task.name} 的影片`}
              type="text"
              size="small"
              icon={<EyeOutlined />}
              onClick={() => onViewMovies(task)}
            />
          </Tooltip>
          {hasActorUrl && (
            <Tooltip title={actressProfileId ? '查看女优资料' : '获取女优资料'}>
              <Button
                aria-label={`${actressProfileId ? '查看' : '获取'} ${task.name} 的女优资料`}
                type="text"
                size="small"
                icon={actressProfileId ? <UserOutlined /> : <UserAddOutlined />}
                loading={fetchingActressTaskId === task.id}
                onClick={() => onFetchActresses(task)}
              />
            </Tooltip>
          )}
          {canEditOrDelete && (
            <>
              <Tooltip title="编辑">
                <Button
                  aria-label={`编辑 ${task.name}`}
                  type="text"
                  size="small"
                  icon={<EditOutlined />}
                  onClick={() => onEdit(task)}
                />
              </Tooltip>
              <Tooltip title="删除">
                <Button
                  aria-label={`删除 ${task.name}`}
                  type="text"
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  onClick={() => onDelete(task)}
                />
              </Tooltip>
            </>
          )}
        </div>
      </div>
    </article>
  )
}

function TaskListCards({
  tasks,
  loading,
  total,
  runtimeByTaskId,
  runtimeReady,
  keyword,
  onKeywordChange,
  libraryId,
  libraryOptions = [],
  onLibraryChange,
  selectedTaskIds,
  onSelectedTaskIdsChange,
  onBatchRunClick,
  batchRunLoading,
  onEdit,
  onDelete,
  onToggleSkip,
  onRun,
  onStop,
  onRestart,
  onUrlRun,
  onViewMovies,
  onFetchActresses,
  fetchingActressTaskId,
  actressProfileIdByTaskId,
  onTemporaryTaskClick,
  onBatchTaskClick,
  current,
  pageSize,
  onPageChange,
  onPageSizeChange,
}: TaskListCardsProps) {
  const navigate = useNavigate()
  return (
    <div className={styles.taskListShell}>
      <div className={styles.taskListToolbar}>
        <div className={styles.taskListToolbarFilters}>
          <Typography.Text type="secondary">
            {runtimeReady ? `共 ${total} 条` : '同步中'}
          </Typography.Text>
          <Input.Search
            allowClear
            aria-label="搜索任务名称、URL 名称或 URL"
            placeholder="搜索任务名称 / URL 名称 / URL"
            value={keyword}
            onChange={(event) => onKeywordChange(event.target.value)}
            className={styles.taskSearchInput}
          />
          <Select<string>
            aria-label="影视库筛选"
            placeholder="影视库筛选"
            value={libraryId}
            allowClear
            showSearch
            optionFilterProp="label"
            options={libraryOptions.map((library) => ({ value: library.id, label: library.name }))}
            onChange={onLibraryChange}
            style={{ minWidth: 160 }}
          />
        </div>
        <div className={styles.taskListToolbarActions}>
          <Typography.Text type="secondary" className={styles.taskSelectedCount}>
            已选 {selectedTaskIds.length} 个
          </Typography.Text>
          <Button
            icon={<PlayCircleOutlined />}
            disabled={selectedTaskIds.length === 0}
            loading={batchRunLoading}
            onClick={onBatchRunClick}
          >
            批量爬取
          </Button>
          <Button onClick={onTemporaryTaskClick}>
            临时任务
          </Button>
          <Button onClick={onBatchTaskClick}>
            批量新建
          </Button>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => navigate({ to: '/crawler/tasks/new' })}
          >
            新建任务
          </Button>
        </div>
      </div>

      <Spin spinning={loading}>
        {tasks.length > 0 ? (
          <div className={styles.taskGrid}>
            {tasks.map((task) => (
              <TaskCard
                key={task.id}
                task={task}
                runtime={runtimeByTaskId[task.id]}
                runtimeReady={runtimeReady}
                selectedTaskIds={selectedTaskIds}
                onSelectedTaskIdsChange={onSelectedTaskIdsChange}
                onEdit={onEdit}
                onDelete={onDelete}
                onToggleSkip={onToggleSkip}
                onRun={onRun}
                onStop={onStop}
                onRestart={onRestart}
                onUrlRun={onUrlRun}
                onViewMovies={onViewMovies}
                onFetchActresses={onFetchActresses}
                fetchingActressTaskId={fetchingActressTaskId}
                actressProfileIdByTaskId={actressProfileIdByTaskId}
              />
            ))}
          </div>
        ) : (
          <Empty description="暂无任务" className={styles.emptyState} />
        )}
      </Spin>

      {total > 0 && (
        <div className={styles.paginationBar}>
          <Pagination
            current={current}
            pageSize={pageSize}
            total={total}
            showSizeChanger
            pageSizeOptions={['20', '40', '80', '160']}
            showTotal={(count) => `共 ${count} 条`}
            onChange={(page, size) => {
              onPageChange(page)
              if (size !== pageSize) {
                onPageSizeChange(size)
              }
            }}
          />
        </div>
      )}
    </div>
  )
}

export default TaskListCards
