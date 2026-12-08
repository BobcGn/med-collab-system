import { useState } from 'react'
import { Alert, App as AntApp, Button, Card, Empty, Form, Input, Select, Tag } from 'antd'
import { useAuthState } from '../hooks/useAuthState'
import { useNotificationsSnapshot } from '../hooks/useNotificationsSnapshot'
import { formatDateTime } from '../lib/display'
import { ADMIN_ROLE } from '../lib/constants'

export default function AnnouncementsPage() {
  const { message } = AntApp.useApp()
  const { notifications, connectionStatus, socketRef } = useNotificationsSnapshot()
  const auth = useAuthState()
  const [form] = Form.useForm()
  const [publishing, setPublishing] = useState(false)

  const isAdmin = auth.user?.role === ADMIN_ROLE
  const connected = connectionStatus === 'connected'

  const publishAnnouncement = async (values) => {
    if (!socketRef.current) {
      message.error('公告通道未连接，请稍后重试。')
      return
    }

    setPublishing(true)
    try {
      socketRef.current.send(JSON.stringify({
        type: 'publish',
        title: values.title.trim(),
        content: values.content.trim(),
        priority: values.priority,
      }))
      form.resetFields()
      message.success('公告已发布。')
    } catch (error) {
      message.error(error.message || '公告发布失败。')
    } finally {
      setPublishing(false)
    }
  }

  return (
    <div className="page-grid">
      <Card
        title="系统公告"
        extra={<Tag color={connected ? 'green' : 'default'}>{connected ? '已连接' : '未连接'}</Tag>}
      >
        {!connected ? (
          <Alert className="state-block" type="warning" showIcon title="公告通道未连接，发布功能不可用。" />
        ) : null}

        {isAdmin ? (
          <Form
            form={form}
            layout="vertical"
            requiredMark
            initialValues={{ title: '', content: '', priority: 'normal' }}
            onFinish={publishAnnouncement}
          >
            <div className="form-grid two-column">
              <Form.Item name="title" label="公告标题" rules={[{ required: true, message: '请输入公告标题' }]}>
                <Input placeholder="请输入公告标题" />
              </Form.Item>
              <Form.Item name="priority" label="优先级" rules={[{ required: true, message: '请选择优先级' }]}>
                <Select
                  options={[
                    { value: 'normal', label: '普通' },
                    { value: 'important', label: '重要' },
                    { value: 'urgent', label: '紧急' },
                  ]}
                />
              </Form.Item>
            </div>
            <Form.Item name="content" label="公告内容" rules={[{ required: true, message: '请输入公告内容' }]}>
              <Input.TextArea rows={4} placeholder="请输入公告内容" />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={publishing} disabled={!connected}>
              发布公告
            </Button>
          </Form>
        ) : null}
      </Card>

      <Card title="公告列表">
        {notifications.length === 0 ? (
          <Empty description="当前没有公告，新公告会实时推送到这个页面。" />
        ) : (
          <div className="notification-list">
            {notifications.map((item) => (
              <article key={item.id} className="notification-card">
                <div className="notification-top">
                  <Tag color={item.priority === 'urgent' ? 'red' : item.priority === 'important' ? 'orange' : 'default'}>
                    {item.priority === 'urgent' ? '紧急' : item.priority === 'important' ? '重要' : '普通'}
                  </Tag>
                  <span>{formatDateTime(item.createdAt)}</span>
                </div>
                <h3>{item.title}</h3>
                <p>{item.content}</p>
                <small>发送人：{item.senderName || '系统'}</small>
              </article>
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}
