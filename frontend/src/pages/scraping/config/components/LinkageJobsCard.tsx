import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { Alert, App, Button, Card, Popconfirm, Space, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { listLinkageJobs, retryLinkageJob, type LinkageJob } from '@/api/scraping/linkage'
import { getErrorMessage } from '../utils/error'

const STEPS: Record<string, string> = {
  generate: '等待存储空闲 / 生成 STRM', generate_sent: '确认 STRM 请求结果',
  wait_files: '等待文件生成并稳定', scan: '扫描目录', create_scrape: '创建刮削任务',
  scrape: '自动刮削', refresh: '刷新 Jellyfin', done: '完成',
}
const STATUS: Record<string, { text: string; color: string }> = {
  queued: { text: '等待执行', color: 'blue' }, running: { text: '执行中', color: 'processing' },
  failed: { text: '失败', color: 'error' }, success: { text: '完成', color: 'success' },
}

export default function LinkageJobsCard() {
  const [page, setPage] = useState(1)
  const { message } = App.useApp()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['scraping', 'linkage', page], queryFn: () => listLinkageJobs(page),
    refetchInterval: 5000,
  })
  const retry = useMutation({
    mutationFn: (id: string) => retryLinkageJob(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['scraping', 'linkage'] })
      message.success('已从失败阶段重新排队')
    },
    onError: (error) => message.error(getErrorMessage(error)),
  })
  const columns: ColumnsType<LinkageJob> = [
    { title: '来源', key: 'source', render: (_, job) => job.source === 'storage' || job.source_storage_task_id ? '存储完成' : '手动生成' },
    { title: '状态', dataIndex: 'status', render: (status: string) => <Tag color={STATUS[status]?.color}>{STATUS[status]?.text ?? status}</Tag> },
    { title: '当前阶段', dataIndex: 'step', render: (step: string) => STEPS[step] ?? step },
    { title: '影片', dataIndex: 'movie_count', width: 70 },
    { title: '说明', dataIndex: 'error_message', render: (value: string | null) => value ? <Typography.Text type="danger">{value}</Typography.Text> : '-' },
    { title: '创建时间', dataIndex: 'created_at', render: (value: string | null) => value ? new Date(value).toLocaleString() : '-' },
    {
      title: '操作', key: 'actions', render: (_, job) => <Space wrap>
        {job.scraping_task_ids.map((id, index) => <Button key={id} type="link" size="small" onClick={() => void navigate({
          to: '/scraping/tasks/$id', params: { id },
        })}>刮削任务{job.scraping_task_ids.length > 1 ? index + 1 : ''}</Button>)}
        {job.status === 'failed' && <Popconfirm
          title="从失败阶段重试？"
          description={job.step === 'generate_sent'
            ? '请求结果不确定，重试可能再次触发 STRM，请先确认外部生成状态。'
            : '已成功的刮削条目会保留，仅继续未完成的部分。'}
          okText="确认重试" cancelText="取消" onConfirm={() => retry.mutateAsync(job.id).then(() => undefined)}
        ><Button size="small" aria-label="重试" loading={retry.isPending && retry.variables === job.id}>重试</Button></Popconfirm>}
      </Space>,
    },
  ]
  return <Card title="联动执行记录" extra={<Button onClick={() => void query.refetch()} loading={query.isFetching}>刷新</Button>}>
    <Typography.Paragraph type="secondary">
      STRM 生成 → 文件稳定 → 目录扫描 → 自动刮削 → 按开关刷新 Jellyfin。重启后继续未完成的阶段。
    </Typography.Paragraph>
    {query.isError && <Alert type="error" showIcon title="联动记录加载失败" description={getErrorMessage(query.error)} />}
    <Table<LinkageJob> rowKey="id" columns={columns} dataSource={query.data?.rows ?? []}
      loading={query.isLoading} scroll={{ x: 850 }}
      pagination={{ current: page, pageSize: 10, total: query.data?.total ?? 0, onChange: setPage, showSizeChanger: false }}
    />
  </Card>
}
