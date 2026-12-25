import { useCallback, useEffect, useState } from 'react'
import {
  Alert,
  App,
  Button,
  Card,
  Form,
  Input,
  Spin,
  Tag,
} from 'antd'
import {
  ApiOutlined,
  ClockCircleOutlined,
  FolderOpenOutlined,
  ScanOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import {
  getScrapingConfig,
  revealScrapingSecret,
  runScrapingScan,
  runScrapingStrm,
  updateScrapingConfig,
  type ScrapingConfig,
  type ScrapingConfigUpdate,
  type ScrapingScanSummary,
} from '@/api/scraping/scrapingConfig'
import { FullWidthNumberInput, SavedSecretInput } from '@/components/common'
import DirectoryPathInput from './components/DirectoryPathInput'
import LinkageJobsCard from './components/LinkageJobsCard'
import { useQueryClient } from '@tanstack/react-query'
import JellyfinConfigSection from './components/JellyfinConfigSection'
import { getErrorMessage, isFormValidationError } from './utils/error'
import styles from './MediaSettingsPage.module.less'

type FormValues = {
  base_url: string
  api_key?: string
  directory_id: number
  trigger_delay_seconds: number
  scrape_root: string
  jellyfin_base_url: string
  jellyfin_api_key?: string
  jellyfin_delete_media_root: string
  jellyfin_delete_webhook_enabled: boolean
  jellyfin_delete_webhook_secret?: string
  jellyfin_auto_refresh_enabled: boolean
  jellyfin_watch_sync_enabled: boolean
  jellyfin_watch_sync_schedule_type: 'daily' | 'weekly'
  jellyfin_watch_sync_time_of_day: string
  jellyfin_watch_sync_weekdays: number[]
}

const DEFAULT_BASE_URL = 'http://192.168.0.36:12333'

export default function MediaSettingsPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [form] = Form.useForm<FormValues>()
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [running, setRunning] = useState(false)
  const [apiKeyConfigured, setApiKeyConfigured] = useState(false)
  const [maskedApiKey, setMaskedApiKey] = useState('')
  const [jellyfinKeyConfigured, setJellyfinKeyConfigured] = useState(false)
  const [maskedJellyfinKey, setMaskedJellyfinKey] = useState('')
  const [webhookSecretConfigured, setWebhookSecretConfigured] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [scanSummary, setScanSummary] = useState<ScrapingScanSummary | null>(null)

  const applyConfig = useCallback(
    (config: ScrapingConfig) => {
      form.setFieldsValue({
        base_url: config.base_url,
        api_key: '',
        directory_id: config.directory_id ?? undefined,
        trigger_delay_seconds: config.trigger_delay_seconds,
        scrape_root: config.scrape_root,
        jellyfin_base_url: config.jellyfin_base_url,
        jellyfin_api_key: '',
        jellyfin_delete_media_root: config.jellyfin_delete_media_root ?? "",
        jellyfin_delete_webhook_enabled: config.jellyfin_delete_webhook_enabled ?? false,
        jellyfin_delete_webhook_secret: "",
        jellyfin_auto_refresh_enabled: config.jellyfin_auto_refresh_enabled,
        jellyfin_watch_sync_enabled: config.jellyfin_watch_sync_enabled,
        jellyfin_watch_sync_schedule_type: config.jellyfin_watch_sync_schedule_type,
        jellyfin_watch_sync_time_of_day: config.jellyfin_watch_sync_time_of_day,
        jellyfin_watch_sync_weekdays: config.jellyfin_watch_sync_weekdays,
      })
      setApiKeyConfigured(config.api_key_configured)
      setMaskedApiKey(config.api_key)
      setJellyfinKeyConfigured(config.jellyfin_api_key_configured)
      setMaskedJellyfinKey(config.jellyfin_api_key)
      setWebhookSecretConfigured(config.jellyfin_delete_webhook_secret_configured ?? false)
    },
    [form],
  )


  const loadConfig = useCallback(async () => {
    setLoading(true)
    try {
      applyConfig(await getScrapingConfig())
    } catch (error: unknown) {
      message.error(getErrorMessage(error))
    } finally {
      setLoading(false)
    }
  }, [applyConfig, message])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- Initial config load on mount is intentional.
    void loadConfig()
  }, [loadConfig])

  const buildPayload = (values: FormValues): ScrapingConfigUpdate => {
    const payload: ScrapingConfigUpdate = {
      base_url: values.base_url,
      directory_id: values.directory_id,
      trigger_delay_seconds: values.trigger_delay_seconds,
      scrape_root: values.scrape_root,
      jellyfin_base_url: values.jellyfin_base_url,
      jellyfin_delete_media_root: values.jellyfin_delete_media_root,
      jellyfin_delete_webhook_enabled: values.jellyfin_delete_webhook_enabled,
      jellyfin_auto_refresh_enabled: values.jellyfin_auto_refresh_enabled,
      jellyfin_watch_sync_enabled: values.jellyfin_watch_sync_enabled,
      jellyfin_watch_sync_schedule_type: values.jellyfin_watch_sync_schedule_type,
      jellyfin_watch_sync_time_of_day: values.jellyfin_watch_sync_time_of_day,
      jellyfin_watch_sync_weekdays: values.jellyfin_watch_sync_schedule_type === 'weekly' ? values.jellyfin_watch_sync_weekdays : [],
    }
    if (values.api_key?.trim()) {
      payload.api_key = values.api_key.trim()
    }
    if (values.jellyfin_api_key?.trim()) payload.jellyfin_api_key = values.jellyfin_api_key.trim()
    if (values.jellyfin_delete_webhook_secret?.trim()) payload.jellyfin_delete_webhook_secret = values.jellyfin_delete_webhook_secret.trim()
    return payload
  }

  const persist = async (values: FormValues): Promise<ScrapingConfig> => {
    const updated = await updateScrapingConfig(buildPayload(values))
    applyConfig(updated)
    return updated
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      await persist(await form.validateFields())
      message.success('媒体服务配置已保存')
    } catch (error: unknown) {
      if (isFormValidationError(error)) return
      message.error(getErrorMessage(error))
    } finally {
      setSaving(false)
    }
  }

  const saveForJellyfin = async (): Promise<boolean> => {
    try {
      await persist(await form.validateFields())
      return true
    } catch (error) {
      if (!isFormValidationError(error)) message.error(getErrorMessage(error))
      return false
    }
  }

  const handleRun = async () => {
    setRunning(true)
    try {
      await persist(await form.validateFields())
      const result = await runScrapingStrm()
      void queryClient.invalidateQueries({ queryKey: ['scraping', 'linkage'] })
      if (result.success) {
        message.success(result.message || '联动任务已加入队列')
      } else {
        message.error(result.message || 'STRM 生成失败')
      }
    } catch (error: unknown) {
      if (isFormValidationError(error)) return
      message.error(getErrorMessage(error))
    } finally {
      setRunning(false)
    }
  }

  const handleScan = async () => {
    setScanning(true)
    try {
      const summary = await runScrapingScan()
      setScanSummary(summary)
      message.success('扫描完成')
    } catch (error: unknown) {
      message.error(getErrorMessage(error))
    } finally {
      setScanning(false)
    }
  }

  const delaySeconds = Form.useWatch('trigger_delay_seconds', form) ?? 30

  return (
    <div className={styles.page}>
      <Spin spinning={loading}>
        <Form
          form={form}
          layout="vertical"
          initialValues={{ base_url: DEFAULT_BASE_URL }}
        >
          <div className={styles.layout}>
            <div className={styles.mainPanel}>
              <Card
                title={
                  <span className={styles.sectionTitle}>
                    <ApiOutlined />
                    服务配置
                  </span>
                }
                className={styles.formCard}
              >
                <div className={styles.fieldGrid}>
                  <Form.Item
                    name="base_url"
                    label="服务地址"
                    rules={[{ required: true, message: '请输入外部服务地址' }]}
                  >
                    <Input placeholder={DEFAULT_BASE_URL} />
                  </Form.Item>

                  <Form.Item className={styles.fieldSpan2} label="API Key">
                    <div className={styles.tokenStack}>
                      {apiKeyConfigured && (
                        <Tag color="blue">已配置: {maskedApiKey}</Tag>
                      )}
                      <Form.Item
                        name="api_key"
                        noStyle
                        rules={[
                          {
                            validator: (_, value?: string) =>
                              apiKeyConfigured || value?.trim()
                                ? Promise.resolve()
                                : Promise.reject(new Error('请输入 API Key')),
                          },
                        ]}
                      >
                        <SavedSecretInput configured={apiKeyConfigured} loadSavedValue={() => revealScrapingSecret('api_key')} placeholder="留空保持不变" />
                      </Form.Item>
                    </div>
                  </Form.Item>

                  <Form.Item
                    name="directory_id"
                    label="目录 ID"
                    rules={[{ required: true, message: '请输入目录 ID' }]}
                  >
                    <FullWidthNumberInput min={1} placeholder="4" />
                  </Form.Item>
                </div>
              </Card>

              <Card
                title={
                  <span className={styles.sectionTitle}>
                    <ClockCircleOutlined />
                    自动触发
                  </span>
                }
                className={styles.formCard}
              >
                <div className={styles.fieldGrid}>
                  <Form.Item
                    name="trigger_delay_seconds"
                    label="触发等待时间（秒）"
                    rules={[{ required: true, message: '请输入触发等待时间' }]}
                  >
                    <FullWidthNumberInput min={10} max={3600} />
                  </Form.Item>
                </div>
                <Alert
                  type="info"
                  showIcon
                  title={`存储队列空闲 ${delaySeconds} 秒后自动调用；等待期间有新任务会重新计时。`}
                />
              </Card>

              <Card
                title={
                  <span className={styles.sectionTitle}>
                    <FolderOpenOutlined />
                    STRM 目录
                  </span>
                }
                className={styles.formCard}
              >
                <div className={styles.fieldGrid}>
                  <Form.Item
                    className={styles.fieldSpan2}
                    name="scrape_root"
                    label="STRM 目录（本地路径）"
                    rules={[{ required: true, message: '请输入STRM 目录' }]}
                    extra="文件夹列表来自服务端文件系统；Docker 部署需先把宿主机目录挂载到容器。"
                  >
                    <DirectoryPathInput placeholder="/mnt/cd2/media" />
                  </Form.Item>
                </div>
              </Card>
              <JellyfinConfigSection configured={jellyfinKeyConfigured} maskedKey={maskedJellyfinKey} webhookSecretConfigured={webhookSecretConfigured} save={saveForJellyfin} />
            </div>

            <div className={styles.sidePanel}>
              <Card
                title="操作"
                className={`${styles.formCard} ${styles.actionCard}`}
              >
                <div className={styles.actions}>
                  <Button
                    type="primary"
                    onClick={() => void handleSave()}
                    loading={saving}
                    disabled={running}
                  >
                    保存配置
                  </Button>
                  <Button
                    icon={<ThunderboltOutlined />}
                    aria-label="立即生成"
                    onClick={() => void handleRun()}
                    loading={running}
                    disabled={saving || scanning}
                  >
                    立即生成
                  </Button>
                  <Button
                    icon={<ScanOutlined />}
                    aria-label="扫描目录"
                    onClick={() => void handleScan()}
                    loading={scanning}
                    disabled={saving || running}
                  >
                    扫描目录
                  </Button>
                  {scanSummary && (
                    <Alert
                      type="success"
                      showIcon
                      title={(
                        <span>
                          扫描 {scanSummary.folders_scanned} 个文件夹，已有元数据 {scanSummary.scraped_folders}，
                          无元数据 {scanSummary.not_scraped_folders}，匹配 {scanSummary.matched_movies} 部电影
                        </span>
                      )}
                    />
                  )}
                </div>
              </Card>
            </div>
          </div>
        </Form>
        <LinkageJobsCard />
      </Spin>
    </div>
  )
}
