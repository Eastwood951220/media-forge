import { useAuthStore } from '@/stores/useAuthStore'
import { useState } from 'react'
import { useKeepAliveContext } from 'keepalive-for-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Form,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd'
import dayjs from 'dayjs'
import {
  fetchAccounts,
  fetchDailyActions,
  verifyAction,
  type ActionResponse,
} from '@/api/sehuatang/accounts'
import { queryKeys } from '@/api/queryKeys'
import { showTime, statusLabels } from '../shared/historyDisplay'
import styles from './HistoryPage.module.less'

const today = () =>
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai' }).format(new Date())
export default function HistoryPage() {
  const scope = useAuthStore((state) => state.sessionScope)
  const { active, _cacheKey } = useKeepAliveContext()
  const visible = active || !_cacheKey
  const [date, setDate] = useState(today)
  const [accountId, setAccountId] = useState<string>()
  const [kind, setKind] = useState<string>()
  const [status, setStatus] = useState<string>()
  const [page, setPage] = useState(1)
  const [busy, setBusy] = useState<string>()
  const { message } = App.useApp()
  const client = useQueryClient()
  const accounts = useQuery({
    queryKey: queryKeys.sehuatang.accounts(scope),
    queryFn: fetchAccounts,
    enabled: visible,
  })
  const filters = { local_date: date, account_id: accountId, kind, status, page, size: 20 }
  const history = useQuery({
    queryKey: queryKeys.sehuatang.history(filters, scope),
    queryFn: () => fetchDailyActions(filters),
    enabled: visible,
    refetchInterval: visible ? 15000 : false,
  })
  const verify = async (r: ActionResponse) => {
    if (!r.account_id) return
    setBusy(r.id)
    try {
      const result = await verifyAction(r.account_id, r.id)
      message.info(result.reason)
      await client.invalidateQueries({ queryKey: ['sehuatang'] })
    } catch {
      /* request layer reports errors */
    } finally {
      setBusy(undefined)
    }
  }
  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <div>
          <Typography.Title level={3}>色花堂操作历史</Typography.Title>
          <Typography.Text type="secondary">
            按北京时间查看每日签到与回帖的计划、执行结果和失败原因。
          </Typography.Text>
        </div>
        <Button loading={history.isFetching} onClick={() => void history.refetch()}>
          刷新记录
        </Button>
      </div>
      <Alert
        type="info"
        showIcon
        title="结果不明的操作不会自动重发；已删除账号的脱敏历史仍会保留。"
      />
      <Card>
        <Form layout="inline" className={styles.filters}>
          <Form.Item label="日期">
            <DatePicker
              allowClear={false}
              value={dayjs(date)}
              onChange={(value) => {
                if (value) {
                  setDate(value.format('YYYY-MM-DD'))
                  setPage(1)
                }
              }}
            />
          </Form.Item>
          <Form.Item label="账号">
            <Select
              aria-label="账号筛选"
              value={accountId}
              allowClear
              placeholder="全部账号（含已删除）"
              className={styles.accountSelect}
              options={accounts.data?.items.map((r) => ({ value: r.id, label: r.name })) ?? []}
              onChange={(v) => {
                setAccountId(v)
                setPage(1)
              }}
            />
          </Form.Item>
          <Form.Item label="动作">
            <Select
              aria-label="动作筛选"
              value={kind}
              allowClear
              placeholder="全部动作"
              className={styles.select}
              options={[
                { value: 'signin', label: '签到' },
                { value: 'reply', label: '回帖' },
                { value: 'rest', label: '休息' },
              ]}
              onChange={(v) => {
                setKind(v)
                setPage(1)
              }}
            />
          </Form.Item>
          <Form.Item label="结果">
            <Select
              aria-label="结果筛选"
              value={status}
              allowClear
              placeholder="全部结果"
              className={styles.statusSelect}
              options={Object.entries(statusLabels).map(([value, label]) => ({ value, label }))}
              onChange={(v) => {
                setStatus(v)
                setPage(1)
              }}
            />
          </Form.Item>
        </Form>
        {history.isError && <Alert type="error" title="记录加载失败，请重试" />}
        <Typography.Paragraph type="secondary">
          {date} · 共 {history.data?.total ?? 0} 条操作
        </Typography.Paragraph>
        <Table<ActionResponse>
          rowKey="id"
          dataSource={history.data?.items ?? []}
          loading={history.isFetching}
          scroll={{ x: 1500 }}
          pagination={{
            current: page,
            pageSize: 20,
            total: history.data?.total ?? 0,
            onChange: setPage,
          }}
          columns={[
            {
              title: '账号',
              dataIndex: 'account_name_snapshot',
              width: 160,
              render: (v, r) => (
                <Space orientation="vertical" size={0}>
                  {v}
                  {!r.account_id && <Tag>已删除</Tag>}
                </Space>
              ),
            },
            {
              title: '动作',
              dataIndex: 'kind',
              width: 70,
              render: (v) => (v === 'signin' ? '签到' : v === 'rest' ? '休息' : '回帖'),
            },
            { title: '计划时间', dataIndex: 'scheduled_at', render: showTime, width: 170 },
            { title: '开始时间', dataIndex: 'started_at', render: showTime, width: 170 },
            { title: '提交意图时间', dataIndex: 'submitted_at', render: showTime, width: 170 },
            { title: '确认时间', dataIndex: 'confirmed_at', render: showTime, width: 170 },
            {
              title: '结果',
              dataIndex: 'status',
              width: 180,
              render: (v) => (
                <Tag
                  color={
                    ['unknown', 'needs_attention'].includes(v)
                      ? 'warning'
                      : v === 'succeeded'
                        ? 'success'
                        : 'default'
                  }
                >
                  {statusLabels[v] ?? v}
                </Tag>
              ),
            },
            {
              title: '板块 / 帖子',
              width: 150,
              render: (_, r) => (
                <Space orientation="vertical" size={0}>
                  {r.board_id ?? '—'}
                  {r.remote_url ? (
                    <a href={r.remote_url} target="_blank" rel="noreferrer">
                      {r.tid}
                    </a>
                  ) : (
                    (r.tid ?? '—')
                  )}
                </Space>
              ),
            },
            { title: '回复内容', dataIndex: 'message_snapshot', width: 220, ellipsis: true },
            { title: '说明', dataIndex: 'safe_message', width: 250 },
            {
              title: '操作',
              width: 110,
              render: (_, r) =>
                r.account_id && ['unknown', 'needs_attention'].includes(r.status) ? (
                  <Button size="small" loading={busy === r.id} onClick={() => void verify(r)}>
                    只读核实
                  </Button>
                ) : null,
            },
          ]}
        />
      </Card>
    </div>
  )
}
