import { useEffect, useState } from 'react'
import {
  Alert,
  App,
  Button,
  Col,
  Divider,
  Card,
  Form,
  Input,
  InputNumber,
  Row,
  Select,
  Space,
  Switch,
} from 'antd'
import {
  createAccount,
  updateAccount,
  type AccountCreate,
  type AccountResponse,
} from '@/api/sehuatang/accounts'
import {
  buildPayload,
  formatMinutes,
  validWindow,
  type FormValues,
} from '../utils/configValidation'

import defaultReplies from '../../../../../../shared/sehuatang_reply_messages.json'

interface Props {
  account?: AccountResponse
  disabled?: boolean
  onSaved: (account: AccountResponse) => void
}
const questions = [
  '无安全问题',
  '母亲的名字',
  '爷爷的名字',
  '父亲出生的城市',
  '您其中一位老师的名字',
  '您个人计算机的型号',
  '您最喜欢的餐馆名称',
  '驾驶执照最后四位数字',
]
const times = Array.from({ length: 97 }, (_, i) => ({
  value: i * 15,
  label: formatMinutes(i * 15),
}))
export default function AccountSettingsForm({ account, disabled, onSaved }: Props) {
  const [form] = Form.useForm<FormValues>()
  const [saving, setSaving] = useState(false)
  const { message } = App.useApp()
  const mode = Form.useWatch('auth_mode', form)
  const replies = Form.useWatch('reply_enabled', form)
  const question = Form.useWatch('question_id', form)
  useEffect(() => {
    form.resetFields()
    form.setFieldsValue({
      name: '色花堂',
      auth_mode: 'browser',
      question_id: 0,
      enabled: false,
      signin_enabled: true,
      reply_enabled: false,
      reply_count: 1,
      signin_window_start: 0,
      signin_window_end: 1440,
      reply_window_start: 0,
      reply_window_end: 1440,
      ...account,
      board_text: account?.board_ids?.join('\n') ?? '',
      message_text: account ? (account.reply_messages ?? []).join('\n') : defaultReplies.join('\n'),
      password: '',
      answer: '',
      cookie_json: '',
    })
  }, [account, form])
  const save = async () => {
    try {
      const values = await form.validateFields()
      const payload = buildPayload(values, Boolean(account))
      setSaving(true)
      const saved = account
        ? await updateAccount(account.id, payload)
        : await createAccount(payload as AccountCreate)
      message.success('配置已保存')
      onSaved(saved)
      form.setFieldsValue({ password: '', answer: '', cookie_json: '' })
    } catch (error) {
      if (error instanceof Error) message.error(error.message)
    } finally {
      setSaving(false)
    }
  }
  const windowFields = (kind: 'signin' | 'reply', label: string) => (
    <Form.Item label={label} required>
      <Row gutter={12}>
        <Col span={12}>
          <Form.Item name={`${kind}_window_start`} noStyle rules={[{ required: true }]}>
            <Select aria-label={`${label}开始`} options={times.filter((x) => x.value < 1440)} />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item
            name={`${kind}_window_end`}
            noStyle
            dependencies={[`${kind}_window_start`]}
            rules={[
              { required: true },
              {
                validator: (_, end) =>
                  validWindow(form.getFieldValue(`${kind}_window_start`), end)
                    ? Promise.resolve()
                    : Promise.reject(new Error('结束时间必须晚于开始时间')),
              },
            ]}
          >
            <Select aria-label={`${label}结束`} options={times.filter((x) => x.value > 0)} />
          </Form.Item>
        </Col>
      </Row>
    </Form.Item>
  )
  return (
    <Card
      title="站点与自动化配置"
      extra={
        <Button type="primary" onClick={() => void save()} loading={saving} disabled={disabled}>
          保存配置
        </Button>
      }
    >
      <Form form={form} layout="vertical" autoComplete="off" disabled={disabled || saving}>
        <Alert
          type="info"
          showIcon
          title="使用独立 Docker Chrome 的持久登录会话。请在 Chrome 中登录，遇到验证时人工处理。"
        />
        <Divider>登录配置</Divider>
        <Form.Item name="name" hidden rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item label="站点入口">
          <Input value="https://www.sehuatang.org/index.php" readOnly />
        </Form.Item>
        <Form.Item name="auth_mode" label="登录方式">
          <Select
            options={[
              { value: 'browser', label: 'Docker Chrome（CDP）' },
              { value: 'cookie', label: 'Cookie JSON（旧版）', disabled: true },
              { value: 'password', label: '账号密码（旧版）', disabled: true },
            ]}
          />
        </Form.Item>
        {mode === 'browser' ? (
          <Alert type="info" showIcon title="在 Docker Chrome 中手动登录，不需要保存密码或 Cookie。" />
        ) : mode === 'password' ? (
          <>
            <Form.Item name="username" label="用户名" rules={[{ required: true }]}>
              <Input autoComplete="off" />
            </Form.Item>
            <Form.Item
              name="password"
              label="密码"
              extra={
                account?.has_password ? '已保存密码；留空保留，切换登录方式需重新填写' : undefined
              }
              rules={[
                {
                  required: !account?.has_password || account.auth_mode !== mode,
                },
              ]}
            >
              <Input.Password autoComplete="new-password" />
            </Form.Item>
            <Form.Item name="question_id" label="安全问题">
              <Select options={questions.map((label, value) => ({ value, label }))} />
            </Form.Item>
            {Boolean(question) && (
              <Form.Item
                name="answer"
                label="安全问题答案"
                rules={[
                  {
                    required: !account?.has_answer || account.question_id !== question,
                  },
                ]}
              >
                <Input.Password autoComplete="new-password" />
              </Form.Item>
            )}
          </>
        ) : (
          <Form.Item
            name="cookie_json"
            label="Cookie JSON 数组"
            extra={
              account?.has_cookies ? '已保存 Cookie；留空保留，输入新数组覆盖原 Cookie' : undefined
            }
            rules={[{ required: !account?.has_cookies || account.auth_mode !== mode }]}
          >
            <Input.TextArea
              autoComplete="off"
              rows={5}
              placeholder='[{"name":"…","value":"…","domain":".sehuatang.org","path":"/"}]'
            />
          </Form.Item>
        )}
        <Form.Item name="enabled" label="启用账号自动任务" valuePropName="checked">
          <Switch />
        </Form.Item>
        <Alert
          type="info"
          showIcon
          title="每日访问不休息；回帖每周随机休息 1–2 天，休息日不回帖；周计划保存后不会因重启重新抽取。"
        />
        <Divider>每日访问</Divider>
        <Form.Item name="signin_enabled" label="自动访问" valuePropName="checked">
          <Switch />
        </Form.Item>
        {windowFields('signin', '访问时间范围（北京时间）')}
        <Divider>随机回帖</Divider>
        <Form.Item name="reply_enabled" label="自动回帖" valuePropName="checked">
          <Switch />
        </Form.Item>
        {replies && (
          <>
            {windowFields('reply', '回帖时间范围（北京时间）')}
            <Form.Item
              name="reply_count"
              label="每日回复总数"
              extra="所有板块合计，首页候选不足时减少数量"
              rules={[{ required: true }]}
            >
              <InputNumber min={1} max={5} />
            </Form.Item>
            <Form.Item
              name="board_text"
              label="候选板块"
              extra="每行一个板块 ID 或本站板块链接，只取各板块第一页"
              rules={[{ required: true, whitespace: true }]}
            >
              <Input.TextArea
                rows={3}
                placeholder="103&#10;104"
              />
            </Form.Item>
            <Form.Item
              name="message_text"
              label="回复语句池"
              extra="每行一条，每次随机选择"
              rules={[{ required: true, whitespace: true }]}
            >
              <Input.TextArea rows={5} />
            </Form.Item>
            <Button
              disabled={disabled || saving}
              onClick={() => {
                const current = String(form.getFieldValue('message_text') ?? '')
                  .split('\n')
                  .map((line) => line.trim())
                  .filter(Boolean)
                form.setFieldValue(
                  'message_text',
                  [...new Set([...current, ...defaultReplies])].join('\n'),
                )
              }}
            >
              添加默认回复
            </Button>
          </>
        )}
        <Space orientation="vertical">
          <Alert
            type="warning"
            showIcon
            title="访问与回帖分别随机安排，操作至少间隔 5 分钟。遇到人工验证会暂停，结果不明不会自动重发。"
          />
        </Space>
      </Form>
    </Card>
  )
}
