import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  Button,
  Card,
  Input,
  InputNumber,
  Popconfirm,
  Space,
  Table,
  Typography,
} from 'antd'
import { useKeepAliveContext } from 'keepalive-for-react'
import { queryKeys } from '@/api/queryKeys'
import { fetchAccounts } from '@/api/sehuatang/accounts'
import {
  cancelCollection,
  retryCollection,
  addCollection,
  addSubscription,
  listCatalog,
  removeSubscription,
  type Section,
  type CatalogRow,
} from '@/api/sehuatang/catalog'
import { useAuthStore } from '@/stores/useAuthStore'

function Catalog({ section }: { section: Section }) {
  const scope = useAuthStore((s) => s.sessionScope)
  const { active, _cacheKey } = useKeepAliveContext()
  const visible = active || !_cacheKey
  const client = useQueryClient()
  const account = useQuery({
    queryKey: queryKeys.sehuatang.accounts(scope),
    queryFn: fetchAccounts,
    enabled: visible,
  })
  const a = account.data?.items[0]
  const [fid, setFid] = useState(''),
    [keyword, setKeyword] = useState(''),
    [author, setAuthor] = useState('')
  const [start, setStart] = useState(1),
    [end, setEnd] = useState(1),
    [page, setPage] = useState(1)
  const [intervalHours, setIntervalHours] = useState(0)
  const [sid, select] = useState<number>()
  const topics = section === 'topics' || sid !== undefined,
    jobs = section === 'jobs'
  const key = ['forum-catalog', scope, a?.id]
  const params = {
    page,
    fid: section === 'topics' ? fid : undefined,
    keyword: section === 'topics' ? keyword : undefined,
    sid,
  }
  const q = useQuery({
    queryKey: [...key, section, params],
    enabled: !!a && visible,
    queryFn: () => listCatalog(a!.id, topics ? 'topics' : section, params),
    refetchInterval: jobs && visible ? 15000 : false,
  })
  const m = useMutation({
    mutationFn: async (del?: number | { cancel: number }) => {
      if (!a) return
      if (typeof del === 'object') await cancelCollection(a.id, del.cancel)
      else if (del !== undefined && jobs) await retryCollection(a.id, del)
      else if (del !== undefined) await removeSubscription(a.id, del)
      else if (jobs)
        await addCollection(a.id, {
          fid,
          page: start,
          last_page: end,
          interval_hours: intervalHours,
        })
      else await addSubscription(a.id, { fid, keyword, author })
    },
    onSuccess: () => {
      setPage(1)
      return client.invalidateQueries({ queryKey: key })
    },
  })
  const valid = /^[1-9][0-9]{0,9}$/.test(fid)
  return (
    <Card
      title={
        { topics: '板块浏览', jobs: '采集任务', subscriptions: '订阅管理' }[
          section
        ]
      }
    >
      <Space orientation="vertical" style={{ width: '100%' }}>
        {!a && !account.isLoading && (
          <Alert
            type="warning"
            title={
              account.isError ? '读取账号失败' : '请先在色花堂配置中建立账号'
            }
          />
        )}
        <Typography.Text type="secondary">
          {section === 'topics'
            ? '浏览已采集的帖子；首次使用请先创建采集任务。'
            : jobs
              ? '每次采集 1–20 页；账号暂停时停止处理。'
              : '每小时检查订阅板块首页。「查看新帖」展示订阅建立后首次发现的匹配帖子。'}
        </Typography.Text>
        {sid === undefined ? (
          <Space wrap>
            <Input
              aria-label="板块 ID"
              placeholder="板块 ID"
              value={fid}
              onChange={(e) => {
                setFid(e.target.value)
                setPage(1)
              }}
            />
            {!jobs && (
              <Input
                placeholder="标题关键词"
                value={keyword}
                maxLength={100}
                onChange={(e) => {
                  setKeyword(e.target.value)
                  setPage(1)
                }}
              />
            )}
            {!topics && !jobs && (
              <Input
                placeholder="作者（可选）"
                value={author}
                maxLength={100}
                onChange={(e) => setAuthor(e.target.value)}
              />
            )}
            {jobs && (
              <>
                重复间隔（小时，0 为单次）
                <InputNumber
                  min={0}
                  max={168}
                  precision={0}
                  value={intervalHours}
                  onChange={(v) => setIntervalHours(v ?? 0)}
                />
                起始页
                <InputNumber
                  min={1}
                  max={999}
                  precision={0}
                  value={start}
                  onChange={(v) => setStart(v ?? 1)}
                />
                结束页
                <InputNumber
                  min={start}
                  max={Math.min(999, start + 19)}
                  precision={0}
                  value={end}
                  onChange={(v) => setEnd(v ?? 1)}
                />
              </>
            )}
            {!topics && (
              <Button
                type="primary"
                disabled={
                  !a ||
                  !valid ||
                  (jobs &&
                    (end < start ||
                      end - start >= 20 ||
                      !a.enabled ||
                      a.paused))
                }
                loading={m.isPending}
                onClick={() => m.mutate(undefined)}
              >
                {jobs ? '创建采集任务' : '添加订阅'}
              </Button>
            )}
          </Space>
        ) : (
          <Button
            onClick={() => {
              select(undefined)
              setPage(1)
            }}
          >
            返回订阅
          </Button>
        )}
        {(q.isError || m.isError) && (
          <Alert type="error" title={String(m.error ?? q.error)} />
        )}
        <Table<CatalogRow>
          rowKey="id"
          expandable={
            jobs
              ? {
                  rowExpandable: (r) => !!r.events?.length,
                  expandedRowRender: (r) => (
                    <ul aria-label="最近 50 条执行记录">
                      {r.events?.map((event, index) => (
                        <li key={index}>
                          {new Date(event.at).toLocaleString()} · 第{' '}
                          {event.page} 页：{event.message}
                        </li>
                      ))}
                    </ul>
                  ),
                }
              : undefined
          }
          loading={q.isFetching}
          dataSource={q.data?.items ?? []}
          pagination={{
            current: page,
            pageSize: 20,
            total: q.data?.total ?? 0,
            onChange: setPage,
            showSizeChanger: false,
          }}
          columns={[
            { title: '板块 ID', dataIndex: 'fid' },
            ...(topics
              ? [
                  {
                    title: '主题',
                    render: (_: unknown, r: CatalogRow) => (
                      <a href={r.url} target="_blank" rel="noreferrer">
                        {r.title}
                      </a>
                    ),
                  },
                  { title: '作者', dataIndex: 'author' },
                  {
                    title: '首次发现',
                    render: (_: unknown, r: CatalogRow) =>
                      r.discovered
                        ? new Date(r.discovered).toLocaleString()
                        : '—',
                  },
                ]
              : jobs
                ? [
                    { title: '任务号', dataIndex: 'id' },
                    {
                      title: '状态',
                      render: (_: unknown, r: CatalogRow) =>
                        ({
                          waiting: '等待下次采集',
                          cancelled: '已取消',
                          pending: '队列中',
                          completed: '完成',
                          failed: '失败',
                        })[r.status ?? ''],
                    },
                    {
                      title: '页码',
                      render: (_: unknown, r: CatalogRow) =>
                        r.page + ' / ' + r.last_page,
                    },
                    {
                      title: '下次执行',
                      render: (_: unknown, r: CatalogRow) =>
                        r.next_run
                          ? new Date(r.next_run).toLocaleString()
                          : '—',
                    },
                    { title: '本轮新增', dataIndex: 'added' },
                    { title: '执行记录', dataIndex: 'note' },
                    {
                      title: '操作',
                      render: (_: unknown, r: CatalogRow) =>
                        r.status === 'pending' || r.status === 'waiting' ? (
                          <Popconfirm
                            title="取消后不再采集后续页面或周期，已采集记录保留。"
                            onConfirm={() => m.mutate({ cancel: r.id })}
                          >
                            <Button>取消任务</Button>
                          </Popconfirm>
                        ) : (
                          r.status === 'failed' && (
                            <Button onClick={() => m.mutate(r.id)}>
                              从本页重试
                            </Button>
                          )
                        ),
                    },
                  ]
                : [
                    { title: '标题关键词', dataIndex: 'keyword' },
                    { title: '作者', dataIndex: 'author' },
                    {
                      title: '操作',
                      render: (_: unknown, r: CatalogRow) => (
                        <Space>
                          <Button
                            onClick={() => {
                              select(r.id)
                              setPage(1)
                            }}
                          >
                            查看新帖
                          </Button>
                          <Popconfirm
                            title="取消这条订阅？"
                            onConfirm={() => m.mutate(r.id)}
                          >
                            <Button danger>取消订阅</Button>
                          </Popconfirm>
                        </Space>
                      ),
                    },
                  ]),
          ]}
        />
      </Space>
    </Card>
  )
}
export const TopicsPage = () => <Catalog section="topics" />
export const JobsPage = () => <Catalog section="jobs" />
export const SubscriptionsPage = () => <Catalog section="subscriptions" />
