import { useKeepAliveContext } from 'keepalive-for-react'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { App, Button, Drawer, Select, Space, Table, Tag } from 'antd'
import { fetchActions, verifyAction, type AccountResponse } from '@/api/sehuatang/accounts'
import { queryKeys } from '@/api/queryKeys'
export const statusLabels: Record<string, string> = {
  pending: '待执行',
  running: '执行中',
  succeeded: '已核实成功',
  already_done: '今日已完成',
  skipped: '已跳过',
  failed: '失败',
  needs_attention: '需要人工处理',
  unknown: '结果不明，禁止重发',
  cancelled: '已取消',
}
export const showTime = (value?: string) =>
  value
    ? new Date(
        value.endsWith('Z') || /[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z',
      ).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
    : '—'
export default function ActionHistoryDrawer({
  account,
  onClose,
}: {
  account?: AccountResponse
  onClose: () => void
}) {
  const { active, _cacheKey } = useKeepAliveContext()
  const visible = active || !_cacheKey
  const [page, setPage] = useState(1)
  const [status, setStatus] = useState<string>()
  const [busy, setBusy] = useState<string>()
  const { message } = App.useApp()
  const client = useQueryClient()
  const filters = { page, size: 20, status }
  const query = useQuery({
    queryKey: queryKeys.sehuatang.actions(account?.id ?? '', filters),
    queryFn: () => fetchActions(account!.id, filters),
    enabled: Boolean(account) && visible,
    refetchInterval: account && visible ? 15000 : false,
  })
  const verify = async (id: string) => {
    setBusy(id)
    try {
      const result = await verifyAction(account!.id, id)
      message.info(result.reason)
      await client.invalidateQueries({ queryKey: ['sehuatang'] })
    } catch {
      /* request layer reports errors */
    } finally {
      setBusy(undefined)
    }
  }
  return (
    <Drawer
      title={`${account?.name ?? ''} · 执行记录`}
      open={Boolean(account)}
      onClose={onClose}
      size="min(1100px, 100vw)"
    >
      <Space style={{ marginBottom: 16 }}>
        <Select
          aria-label="结果筛选"
          placeholder="全部结果"
          allowClear
          style={{ width: 220 }}
          value={status}
          onChange={(v) => {
            setStatus(v)
            setPage(1)
          }}
          options={Object.entries(statusLabels).map(([value, label]) => ({
            value,
            label,
          }))}
        />
        <Button onClick={() => void query.refetch()}>刷新</Button>
      </Space>
      <Table
        rowKey="id"
        dataSource={query.data?.items ?? []}
        loading={query.isFetching}
        scroll={{ x: 900 }}
        pagination={{
          current: page,
          pageSize: 20,
          total: query.data?.total,
          onChange: setPage,
        }}
        columns={[
          {
            title: '计划时间（北京时间）',
            dataIndex: 'scheduled_at',
            render: showTime,
          },
          {
            title: '动作',
            dataIndex: 'kind',
            render: (v) => (v === 'signin' ? '签到' : '回帖'),
          },
          {
            title: '结果',
            dataIndex: 'status',
            render: (v) => (
              <Tag
                color={
                  v === 'unknown' || v === 'needs_attention'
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
            title: '帖子',
            render: (_, r) =>
              r.remote_url ? (
                <a href={r.remote_url} target="_blank" rel="noreferrer">
                  {r.tid}
                </a>
              ) : (
                (r.tid ?? '—')
              ),
          },
          { title: '回复内容', dataIndex: 'message_snapshot', ellipsis: true },
          { title: '说明', dataIndex: 'safe_message' },
          {
            title: '操作',
            render: (_, r) =>
              ['unknown', 'needs_attention'].includes(r.status) ? (
                <Button size="small" loading={busy === r.id} onClick={() => void verify(r.id)}>
                  只读核实
                </Button>
              ) : null,
          },
        ]}
      />
    </Drawer>
  )
}
