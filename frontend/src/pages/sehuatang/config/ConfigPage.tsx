import { useState } from 'react'
import { Alert, App, Button, Card, Descriptions, Popconfirm, Space, Tag, Typography } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import {
  pauseAccount,
  resumeAccount,
  reply,
  signin,
  testSession,
  type AccountResponse,
} from '@/api/sehuatang/accounts'
import { useAuthStore } from '@/stores/useAuthStore'
import { useSehuatangAccounts } from './hooks/useSehuatangAccounts'
import AccountSettingsForm from './components/AccountSettingsForm'
import { showTime } from '../shared/historyDisplay'
import styles from './ConfigPage.module.less'

function SingleAccountEditor({
  initialAccount,
  disabled,
  onSaved,
}: {
  initialAccount?: AccountResponse
  disabled: boolean
  onSaved: () => void
}) {
  const [account, setAccount] = useState(initialAccount)
  return (
    <AccountSettingsForm
      account={account}
      disabled={disabled}
      onSaved={(saved) => {
        setAccount(saved)
        onSaved()
      }}
    />
  )
}

export default function ConfigPage() {
  const query = useSehuatangAccounts()
  const scope = useAuthStore((state) => state.sessionScope)
  const { message } = App.useApp()
  const [busy, setBusy] = useState(false)
  const row = query.data?.items[0]
  const ready = query.data?.credential_key_ready ?? false
  const canReply = Boolean(
    row &&
    ready &&
    row.enabled &&
    row.reply_enabled &&
    query.data?.writes_verified !== false &&
    !row.paused &&
    row.session_status === 'authenticated' &&
    row.board_ids?.length &&
    row.reply_messages?.length &&
    !busy,
  )
  const duplicate = (query.data?.items.length ?? 0) > 1
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    try {
      await fn()
      await query.refresh()
    } catch {
      /* shared request layer reports errors */
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <div>
          <Typography.Title level={3}>色花堂配置</Typography.Title>
          <Typography.Text type="secondary">通过 Docker Chrome 连接本站，统一管理每日访问和回帖。</Typography.Text>
        </div>
        <Button
          icon={<ReloadOutlined />}
          loading={query.isFetching}
          onClick={() => void query.refetch()}
        >
          刷新状态
        </Button>
      </div>
      {query.isError && <Alert type="error" showIcon title="配置加载失败，请重试" />}
      {query.data && !ready && (
        <Alert
          type="warning"
          showIcon
          title="请在服务器配置 FORUM_CREDENTIAL_KEY 并重启后端，凭据会加密保存。"
        />
      )}
      {query.data?.chrome_configured === false && (
        <Alert type="warning" showIcon title="Docker Chrome CDP 尚未配置，请联系服务器管理员。" />
      )}
      {row && row.chrome_account_bound === false && (
        <Alert type="warning" showIcon title="尚未绑定 Docker Chrome" description={`请在服务器设置 SEHUATANG_CHROME_ACCOUNT_ID=${row.id}`} />
      )}
      {row && row.auth_mode !== 'browser' && (
        <Alert type="warning" showIcon title="请将已有登录方式切换为 Docker Chrome 并保存，再检测登录。" />
      )}
      {duplicate && (
        <Alert
          type="error"
          showIcon
          title="历史配置存在多个账号，请先明确保留一个账号；本页面不会自动删除已有账号或历史。"
        />
      )}
      <div className={styles.configLayout}>
        <div className={styles.configLeft}>
          {query.isLoading ? (
            <Card loading />
          ) : (
            <SingleAccountEditor
              key={`${scope}:${row?.id ?? 'new'}`}
              initialAccount={row}
              disabled={!ready || duplicate || query.isError}
              onSaved={() => void query.refresh()}
            />
          )}
        </div>
        <div className={styles.configRight}>
          <Card
            title="登录与运行状态"
            extra={
              <Tag color={row?.paused ? 'warning' : row?.enabled ? 'processing' : 'default'}>
                {row?.paused ? '已暂停' : row?.enabled ? '已启用' : '未启用'}
              </Tag>
            }
          >
            <Descriptions
              column={1}
              size="small"
              items={[
                {
                  key: 'site',
                  label: '站点',
                  children: (
                    <a href="https://www.sehuatang.org/index.php" target="_blank" rel="noreferrer">
                      www.sehuatang.org
                    </a>
                  ),
                },
                {
                  key: 'session',
                  label: '登录状态',
                  children: !row
                    ? '尚未保存账号'
                    : row.session_status === 'authenticated'
                      ? '登录已确认'
                      : row.session_status === 'needs_attention'
                        ? '需要人工处理'
                        : '待检测',
                },
                { key: 'signin', label: '下次访问', children: showTime(row?.next_signin_at) },
                { key: 'reply', label: '下次回帖', children: showTime(row?.next_reply_at) },
                {
                  key: 'rest',
                  label: '本周回帖休息',
                  children: row?.weekly_rest_days?.join('、') || '启用后生成周计划',
                },
              ]}
            />
            {row?.paused && row.session_status === 'authenticated' ? (
              <Alert
                type="info"
                title="登录已确认，自动任务仍处于暂停状态"
                description="请点击「恢复自动任务」重新安排剩余任务。"
              />
            ) : row?.paused && row.pause_reason ? (
              <Alert type="warning" title={row.pause_reason} />
            ) : null}
            {query.data?.writes_verified === false && (
              <Alert type="info" title="回帖写入尚未验收，当前仅允许每日访问。" />
            )}
            {row?.planning_note && (
              <Typography.Paragraph type="secondary">{row.planning_note}</Typography.Paragraph>
            )}
            <Space wrap className={styles.statusActions}>
              <Button
                disabled={!row || !ready || busy}
                loading={busy}
                onClick={() =>
                  row &&
                  void run(async () => {
                    const result = await testSession(row.id)
                    message.info(result.reason)
                  })
                }
              >
                检测登录
              </Button>
              <Button
                disabled={!row || !ready || !row.enabled || !row.signin_enabled || row.paused || row.session_status !== 'authenticated' || busy}
                onClick={() =>
                  row &&
                  void run(async () => {
                    const result = await signin(row.id)
                    message.info(result.message)
                  })
                }
              >
                访问
              </Button>
              <Popconfirm
                title="确认回帖？"
                description="将使用已保存的板块与回复池随机回帖，允许休息日执行；仍遵守每日上限、时间窗口与 5 分钟间隔。"
                okText="确认回帖"
                cancelText="取消"
                disabled={!canReply}
                onConfirm={() =>
                  run(async () => {
                    if (!row) return
                    const result = await reply(row.id)
                    message.info(result.message)
                  })
                }
              >
                <Button aria-label="回帖" disabled={!canReply}>
                  回帖
                </Button>
              </Popconfirm>
              <Button
                disabled={!row || busy || (row.paused && (!ready || row.session_status !== 'authenticated'))}
                onClick={() =>
                  row && void run(() => (row.paused ? resumeAccount(row.id) : pauseAccount(row.id)))
                }
              >
                {row?.paused ? '恢复自动任务' : '暂停自动任务'}
              </Button>
              <Button href="/sehuatang/history">操作历史</Button>
            </Space>
          </Card>
          <Card title="执行规则">
            <Typography.Paragraph>
              每日访问不休息；回帖每周随机休息 1–2 天，休息日不回帖。周计划会保存，重启不重新抽取。
            </Typography.Paragraph>
            <Typography.Paragraph type="secondary">
              仅取指定板块第一页；每次随机选帖和语句。结果不明不会自动重发，遇到人工验证会暂停。
            </Typography.Paragraph>
            <Alert type="info" showIcon title="真实站点写入需完成验收后启用。" />
          </Card>
        </div>
      </div>
    </div>
  )
}
