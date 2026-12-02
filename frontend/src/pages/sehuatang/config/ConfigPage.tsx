import { useState } from 'react'
import { Alert, App, Button, Card, Empty, Popconfirm, Space, Table, Tag, Typography } from 'antd'
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons'
import {
  deleteAccount,
  pauseAccount,
  resumeAccount,
  signin,
  testSession,
  type AccountResponse,
} from '@/api/sehuatang/accounts'
import { useSehuatangAccounts } from './hooks/useSehuatangAccounts'
import AccountFormDrawer from './components/AccountFormDrawer'
import ActionHistoryDrawer from './components/ActionHistoryDrawer'
import { showTime } from '../shared/historyDisplay'
import styles from './ConfigPage.module.less'
export default function ConfigPage() {
  const query = useSehuatangAccounts()
  const { message } = App.useApp()
  const [editing, setEditing] = useState<AccountResponse>()
  const [open, setOpen] = useState(false)
  const [history, setHistory] = useState<AccountResponse>()
  const [busy, setBusy] = useState<string>()
  const ready = query.data?.credential_key_ready ?? false
  const run = async (id: string, fn: () => Promise<unknown>) => {
    setBusy(id)
    try {
      await fn()
      await query.refresh()
    } catch {
      /* request layer owns error reporting */
    } finally {
      setBusy(undefined)
    }
  }
  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <div>
          <Typography.Title level={3}>色花堂配置</Typography.Title>
          <Typography.Text type="secondary">
            管理登录凭据、每日随机签到和多板块首页随机回帖。
          </Typography.Text>
        </div>
        <Space>
          <Button
            icon={<ReloadOutlined />}
            loading={query.isFetching}
            onClick={() => void query.refetch()}
          >
            刷新
          </Button>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            disabled={!ready}
            onClick={() => {
              setEditing(undefined)
              setOpen(true)
            }}
          >
            新增账号
          </Button>
        </Space>
      </div>
      {query.isError && (
        <Alert
          type="error"
          showIcon
          title="配置加载失败"
          action={<Button onClick={() => void query.refetch()}>重试</Button>}
        />
      )}
      {query.data && !ready && (
        <Alert
          type="warning"
          showIcon
          title="请在服务器配置 FORUM_CREDENTIAL_KEY 后重启后端，才能保存凭据和启用自动任务。"
        />
      )}
      <Alert
        type="info"
        showIcon
        title="站点入口：https://www.sehuatang.org/index.php"
        description="仅读取指定板块第一页；签到和每条回帖分别随机安排。真实站点写入需完成验收，遇到人工验证会暂停。"
      />
      <Card title="账号与自动任务">
        <Table<AccountResponse>
          rowKey="id"
          loading={query.isLoading}
          dataSource={query.data?.items ?? []}
          scroll={{ x: 1150 }}
          locale={{
            emptyText: <Empty description="暂无账号，请先新增账号并检测登录状态" />,
          }}
          columns={[
            {
              title: '账号',
              dataIndex: 'name',
              render: (_, r) => (
                <Space orientation="vertical" size={0}>
                  <strong>{r.name}</strong>
                  <Typography.Text type="secondary">
                    {r.auth_mode === 'cookie' ? 'Cookie 登录' : r.username}
                  </Typography.Text>
                </Space>
              ),
            },
            {
              title: '状态',
              render: (_, r) => (
                <Space orientation="vertical" size={2}>
                  <Tag color={r.paused ? 'warning' : r.enabled ? 'processing' : 'default'}>
                    {r.paused ? '已暂停' : r.enabled ? '已启用' : '未启用'}
                  </Tag>
                  <Typography.Text type="secondary">
                    {r.session_status === 'authenticated'
                      ? '登录已确认'
                      : r.session_status === 'needs_attention'
                        ? '需要人工处理'
                        : '登录待检测'}
                  </Typography.Text>
                  {r.weekly_rest_days?.length ? (
                    <Typography.Text type="secondary">
                      本周休息：{r.weekly_rest_days.join('、')}
                    </Typography.Text>
                  ) : null}
                  {r.pause_reason && (
                    <Typography.Text type="warning">{r.pause_reason}</Typography.Text>
                  )}
                </Space>
              ),
            },
            {
              title: '下次签到',
              dataIndex: 'next_signin_at',
              render: showTime,
            },
            {
              title: '下次回帖',
              render: (_, r) => (
                <Space orientation="vertical" size={0}>
                  {showTime(r.next_reply_at)}
                  {r.reply_enabled && (
                    <Typography.Text type="secondary">每天最多 {r.reply_count} 条</Typography.Text>
                  )}
                  {r.planning_note && (
                    <Typography.Text type="warning">{r.planning_note}</Typography.Text>
                  )}
                </Space>
              ),
            },
            {
              title: '操作',
              width: 370,
              render: (_, r) => (
                <Space wrap>
                  <Button
                    size="small"
                    disabled={!ready || Boolean(busy)}
                    onClick={() => {
                      setEditing(r)
                      setOpen(true)
                    }}
                  >
                    配置
                  </Button>
                  <Button
                    size="small"
                    loading={busy === r.id}
                    disabled={!ready || Boolean(busy)}
                    onClick={() =>
                      void run(r.id, async () => {
                        const result = await testSession(r.id)
                        message.info(result.reason)
                      })
                    }
                  >
                    检测登录
                  </Button>
                  <Button
                    size="small"
                    disabled={!ready || !r.enabled || r.paused || Boolean(busy)}
                    onClick={() =>
                      void run(r.id, async () => {
                        const result = await signin(r.id)
                        message.info(result.message)
                      })
                    }
                  >
                    签到
                  </Button>
                  <Button
                    size="small"
                    disabled={Boolean(busy)}
                    onClick={() =>
                      void run(r.id, () => (r.paused ? resumeAccount(r.id) : pauseAccount(r.id)))
                    }
                  >
                    {r.paused ? '恢复' : '暂停'}
                  </Button>
                  <Button size="small" onClick={() => setHistory(r)}>
                    记录
                  </Button>
                  <Popconfirm
                    title="删除账号及凭据？脱敏历史将保留。"
                    onConfirm={() => run(r.id, () => deleteAccount(r.id))}
                  >
                    <Button size="small" danger disabled={Boolean(busy)}>
                      删除
                    </Button>
                  </Popconfirm>
                </Space>
              ),
            },
          ]}
        />
      </Card>
      <AccountFormDrawer
        open={open}
        account={editing}
        onClose={() => setOpen(false)}
        onSaved={() => void query.refresh()}
      />
      {history && (
        <ActionHistoryDrawer
          key={history.id}
          account={history}
          onClose={() => setHistory(undefined)}
        />
      )}
    </div>
  )
}
