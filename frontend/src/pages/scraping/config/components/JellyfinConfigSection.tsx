import { SavedSecretInput } from '@/components/common'
import { revealScrapingSecret } from '@/api/scraping/scrapingConfig'
import { useCallback, useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useJellyfinRefreshStore } from '@/stores/useJellyfinRefreshStore'
import { Alert, App, Button, Card, Checkbox, Form, Input, Segmented, Space, Switch, Tag, Typography } from 'antd'
import {
  getJellyfinWatchStatus,
  listJellyfinLibraries,
  refreshJellyfinLibraries,
  syncJellyfinWatch,
  testJellyfinConnection,
  type JellyfinLibrary,
  type JellyfinWatchStatus,
} from '@/api/jellyfin'
import { getErrorMessage } from '../utils/error'

const weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((label, value) => ({ label, value }))

interface Props {
  configured: boolean
  maskedKey: string
  webhookSecretConfigured: boolean
  save: () => Promise<boolean>
}

export default function JellyfinConfigSection({ configured, maskedKey, webhookSecretConfigured, save }: Props) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const form = Form.useFormInstance()
  const scheduleType = Form.useWatch('jellyfin_watch_sync_schedule_type', form)
  const syncEnabled = Form.useWatch('jellyfin_watch_sync_enabled', form)
  const webhookEnabled = Form.useWatch('jellyfin_delete_webhook_enabled', form)
  const callbackUrl = new URL('/api/jellyfin/webhook', window.location.origin).href
  const [libraries, setLibraries] = useState<JellyfinLibrary[]>([])
  const [status, setStatus] = useState<JellyfinWatchStatus | null>(null)
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    try {
      const [items, state] = await Promise.all([listJellyfinLibraries(), getJellyfinWatchStatus()])
      setLibraries(items)
      setStatus(state)
    } catch {
      setLibraries([])
    }
  }, [])

  useEffect(() => {
    if (configured) void load()
  }, [configured, load])

  const refreshLists = () => {
    void queryClient.invalidateQueries({ queryKey: ['jellyfin', 'librarySnapshot'] })
    void queryClient.invalidateQueries({ queryKey: ['scrapingTasks'] })
    void queryClient.invalidateQueries({ queryKey: ['crawlerTasks'] })
    void queryClient.invalidateQueries({ queryKey: ['movies'] })
    useJellyfinRefreshStore.getState().notify()
  }

  const action = async (kind: string) => {
    setBusy(kind)
    try {
      if (!(await save())) return
      if (kind === 'test') {
        const result = await testJellyfinConnection()
        message.success(`连接成功，发现 ${result.library_count} 个影视库`)
      } else if (kind === 'refresh') {
        const result = await refreshJellyfinLibraries()
        refreshLists()
        const failed = result.libraries.filter((item) => !item.accepted)
        const synced = `已同步 ${result.membership.matched_count} 部电影的影视库归属${webhookEnabled ? `；删除联动精确绑定 ${result.membership.delete_bound_count ?? 0} 部` : ""}`
        if (failed.length) message.warning(`${failed.length} 个影视库刷新失败；${synced}`)
        else message.success(`已触发 ${result.libraries.length} 个影视库刷新；${synced}`)
      } else {
        const result = await syncJellyfinWatch()
        refreshLists()
        message.success(`已同步 ${result.matched_count} 部电影的观看状态${webhookEnabled ? `；删除联动精确绑定 ${result.delete_bound_count ?? 0} 部` : ""}`)
      }
      await load()
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setBusy('')
    }
  }

  return (
    <Card title="Jellyfin" >
      <Form.Item name="jellyfin_base_url" label="Jellyfin 服务地址" rules={[{ pattern: /^https?:\/\/\S+$/, message: '请输入有效的 Jellyfin 地址' }]}>
        <Input placeholder="http://jellyfin:8096" />
      </Form.Item>
      <Form.Item label="Jellyfin API Key">
        {configured && <Typography.Text>Jellyfin API Key 已配置: {maskedKey}</Typography.Text>}
        <Form.Item name="jellyfin_api_key" noStyle><SavedSecretInput configured={configured} loadSavedValue={() => revealScrapingSecret('jellyfin_api_key')} placeholder="留空保持不变" /></Form.Item>
      </Form.Item>
      <Form.Item name="jellyfin_auto_refresh_enabled" label="生成或删除 STRM 后自动刷新影视库" valuePropName="checked"><Switch /></Form.Item>
      <Form.Item name="jellyfin_delete_webhook_enabled" label="Jellyfin 删除联动" valuePropName="checked"><Switch aria-label="Jellyfin 删除联动" /></Form.Item>
      <Form.Item name="jellyfin_delete_media_root" label="Jellyfin 媒体根目录（可选）" extra="当 Jellyfin 和云存储使用不同的挂载路径时，填写 Jellyfin 内与云端媒体根目录对应的目录；留空使用当前媒体根目录。">
        <Input placeholder="/media" />
      </Form.Item>
      <Form.Item label="Webhook 回调地址">
        <Typography.Text code copyable>{callbackUrl}</Typography.Text>
      </Form.Item>
      <Form.Item label="Webhook 密钥" extra="在 Jellyfin Webhook 中添加同名请求头 X-Jellyfin-Webhook-Secret，密钥不要放在 URL 中。">
        <Space.Compact style={{ width: '100%' }}>
          <Form.Item name="jellyfin_delete_webhook_secret" noStyle rules={[{
            validator: (_, value?: string) =>
              (!value && (!webhookEnabled || webhookSecretConfigured)) || /^[A-Za-z0-9_-]{32,128}$/.test(value ?? '')
                ? Promise.resolve() : Promise.reject(new Error('请生成或填写有效的 Webhook 密钥')),
          }]}>
            <SavedSecretInput configured={webhookSecretConfigured} loadSavedValue={() => revealScrapingSecret('jellyfin_delete_webhook_secret')} placeholder="留空保持不变" />
          </Form.Item>
          <Button onClick={() => form.setFieldValue('jellyfin_delete_webhook_secret', Array.from(crypto.getRandomValues(new Uint8Array(32)), (value) => value.toString(16).padStart(2, '0')).join(''))}>生成 Webhook 密钥</Button>
        </Space.Compact>
      </Form.Item>
      <Alert style={{ marginBottom: 16 }} type={webhookEnabled ? 'warning' : 'info'} showIcon
        title="删除联动仅删除精确匹配的云存储目录"
        description="保存并启用后，先同步观看状态以建立安全绑定。Jellyfin Webhook 请选择 Item Deleted、Movie、Send All Properties，并添加 Content-Type: application/json。挂载异常、STRM 仍存在、目录不匹配或 60 秒内多次删除会被跳过。" />
      <Form.Item name="jellyfin_watch_sync_enabled" label="定时刷新影视库并同步观看状态" valuePropName="checked"><Switch /></Form.Item>
      <Form.Item name="jellyfin_watch_sync_schedule_type" label="同步周期"><Segmented options={[{ label: '每天', value: 'daily' }, { label: '每周', value: 'weekly' }]} /></Form.Item>
      {scheduleType === 'weekly' && <Form.Item name="jellyfin_watch_sync_weekdays" label="星期" rules={[{ validator: (_, value: number[]) => !syncEnabled || value?.length ? Promise.resolve() : Promise.reject(new Error('请选择星期')) }]}><Checkbox.Group options={weekdays} /></Form.Item>}
      <Form.Item name="jellyfin_watch_sync_time_of_day" label="同步时间" rules={[{ required: true, message: '请选择同步时间' }]}><Input type="time" /></Form.Item>
      <Space wrap>
        <Button loading={busy === 'test'} disabled={!!busy} onClick={() => void action('test')}>测试连接</Button>
        <Button loading={busy === 'refresh'} disabled={!!busy} onClick={() => void action('refresh')}>刷新影视库</Button>
        <Button loading={busy === 'sync'} disabled={!!busy} onClick={() => void action('sync')}>同步观看状态</Button>
      </Space>
      {status && <Alert style={{ marginTop: 16 }} type="info" title={status.last_success_at ? `上次同步：${status.last_success_at}` : '观看状态尚未同步'} description={status.last_error ?? undefined} />}
      {libraries.length > 0 && <div style={{ marginTop: 16 }}><Typography.Text strong>影视库目录</Typography.Text>{libraries.map((library) => <div key={library.ItemId}><Tag>{library.Name}</Tag>{library.Locations.map((path) => <Typography.Text key={path} code>{path}</Typography.Text>)}</div>)}</div>}
    </Card>
  )
}
