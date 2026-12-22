import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Checkbox,
  Input,
  Modal,
  Segmented,
  Space,
  Spin,
  Switch,
  Typography,
} from 'antd'
import {
  fetchRecommendationRefreshSchedules,
  updateRecommendationRefreshSchedules,
  type RecommendationRefreshSchedule,
  type RecommendationRefreshSchedulePayload,
  type RecommendationRefreshScheduleTab,
  type RecommendationRefreshScheduleType,
} from '@/api/content/dailyRecommendations/refreshSchedules'
import { queryKeys } from '@/api/queryKeys'
import { formatRefreshTime } from '../constants'
import styles from '../DailyRecommendationPage.module.less'

const WEEKDAY_OPTIONS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map(
  (label, value) => ({ label, value }),
)

const TAB_SCOPE_HINTS: Record<RecommendationRefreshScheduleTab, string> = {
  daily: '刷新 JavDB 首页的今日、昨日推荐',
  playback: '刷新热播的日榜、周榜、月榜',
  top250: '刷新 TOP250「全部」，以及已打开过的年份筛选',
  ranking: '刷新有码、无码、欧美、FC2 的日榜、周榜、月榜',
}

interface RefreshScheduleConfigModalProps {
  open: boolean
  onClose: () => void
}

export function RefreshScheduleConfigModal({
  open,
  onClose,
}: RefreshScheduleConfigModalProps) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [drafts, setDrafts] = useState<RecommendationRefreshSchedule[]>([])
  const [saving, setSaving] = useState(false)

  const query = useQuery({
    queryKey: queryKeys.dailyRecommendations.refreshSchedules(),
    queryFn: fetchRecommendationRefreshSchedules,
    enabled: open,
    staleTime: 0,
  })

  useEffect(() => {
    if (!open || !query.data) return
    setDrafts(query.data.map((row) => ({ ...row, weekdays: [...row.weekdays] })))
  }, [open, query.data])

  const updateDraft = (
    tab: RecommendationRefreshScheduleTab,
    patch: Partial<RecommendationRefreshSchedule>,
  ) => {
    setDrafts((previous) => previous.map((row) => (
      row.tab === tab ? { ...row, ...patch } : row
    )))
  }

  const handleSave = async () => {
    for (const row of drafts) {
      if (!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(row.time_of_day)) {
        message.warning(`${row.label}刷新时间格式应为 HH:mm`)
        return
      }
      if (row.enabled && row.schedule_type === 'weekly' && row.weekdays.length === 0) {
        message.warning(`${row.label}每周定时至少选择一天`)
        return
      }
    }

    const payload: RecommendationRefreshSchedulePayload[] = drafts.map((row) => ({
      tab: row.tab,
      enabled: row.enabled,
      schedule_type: row.schedule_type,
      time_of_day: row.time_of_day,
      weekdays: row.schedule_type === 'weekly' ? row.weekdays : [],
    }))
    setSaving(true)
    try {
      await updateRecommendationRefreshSchedules(payload)
      message.success('定时刷新配置已保存')
      await queryClient.invalidateQueries({
        queryKey: queryKeys.dailyRecommendations.refreshSchedules(),
      })
      onClose()
    } catch {
      // The request layer reports the error.
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      open={open}
      title="定时刷新配置"
      width={780}
      onCancel={onClose}
      onOk={() => void handleSave()}
      okText="保存"
      cancelText="取消"
      confirmLoading={saving}
      okButtonProps={{ autoInsertSpace: false }}
      cancelButtonProps={{ disabled: saving }}
    >
      <Typography.Paragraph type="secondary" className={styles.scheduleIntro}>
        为每个 tab 单独配置自动刷新周期，支持每天或每周执行；各 tab 仍可随时手动刷新。
      </Typography.Paragraph>
      {query.isError && (
        <Alert
          type="error"
          showIcon
          title="定时刷新配置加载失败"
          action={(
            <button type="button" className={styles.scheduleRetry} onClick={() => void query.refetch()}>
              重试
            </button>
          )}
        />
      )}
      <Spin spinning={query.isLoading || (!query.data && !query.isError)}>
        <div className={styles.scheduleList}>
          {drafts.map((row) => (
            <div
              key={row.tab}
              className={styles.scheduleRow}
              data-testid={`refresh-schedule-${row.tab}`}
            >
              <div className={styles.scheduleHeader}>
                <div>
                  <Typography.Text strong>{row.label}</Typography.Text>
                  <div className={styles.scheduleHint}>{TAB_SCOPE_HINTS[row.tab]}</div>
                </div>
                <Switch
                  aria-label={`${row.label}启用定时刷新`}
                  checked={row.enabled}
                  onChange={(checked) => updateDraft(row.tab, { enabled: checked })}
                />
              </div>
              <Space wrap size={10} className={styles.scheduleControls}>
                <Segmented
                  aria-label={`${row.label}执行频率`}
                  options={[
                    { label: '每天', value: 'daily' },
                    { label: '每周', value: 'weekly' },
                  ]}
                  value={row.schedule_type}
                  disabled={!row.enabled}
                  onChange={(value) => updateDraft(row.tab, {
                    schedule_type: value as RecommendationRefreshScheduleType,
                    weekdays: value === 'daily' ? [] : row.weekdays,
                  })}
                />
                <Input
                  aria-label={`${row.label}刷新时间`}
                  type="time"
                  value={row.time_of_day}
                  disabled={!row.enabled}
                  className={styles.scheduleTime}
                  onChange={(event) => updateDraft(row.tab, { time_of_day: event.target.value })}
                />
                {row.schedule_type === 'weekly' && (
                  <Checkbox.Group
                    aria-label={`${row.label}每周执行日`}
                    options={WEEKDAY_OPTIONS}
                    value={row.weekdays}
                    disabled={!row.enabled}
                    onChange={(values) => updateDraft(row.tab, { weekdays: values as number[] })}
                  />
                )}
              </Space>
              <div className={styles.scheduleMeta}>
                {row.enabled
                  ? `下次执行：${row.next_run_at ? formatRefreshTime(row.next_run_at) : '保存后计算'}`
                  : '未启用自动刷新'}
                {row.last_run_at && (
                  <>
                    {' · '}
                    {`上次执行：${formatRefreshTime(row.last_run_at)}`}
                    {row.last_status ? `（${row.last_status}）` : ''}
                    {row.last_message ? ` ${row.last_message}` : ''}
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      </Spin>
    </Modal>
  )
}
