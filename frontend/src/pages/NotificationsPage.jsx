import { useEffect } from 'react'
import { Empty } from 'antd'
import { markSystemNotificationsRead } from '../lib/systemNotifications'
import { useNotificationsSnapshot } from '../hooks/useNotificationsSnapshot'
import { formatDateTime } from '../lib/display'

export default function NotificationsPage() {
  const { notifications, connectionStatus, unreadCount } = useNotificationsSnapshot()

  useEffect(() => {
    markSystemNotificationsRead()
  }, [])

  return (
    <div className="page-grid">
      <section className="panel">
        <div className="section-header">
          <div>
            <h2>消息通知</h2>
            <p>展示来自公告通道的实时消息，打开页面后自动标记为已读。</p>
          </div>
          <span className={`connection-pill ${connectionStatus}`}>{connectionStatus}</span>
        </div>

        <div className="stats-grid compact">
          <article className="stat-card">
            <span>总通知数</span>
            <strong>{notifications.length}</strong>
          </article>
          <article className="stat-card">
            <span>未读数</span>
            <strong>{unreadCount}</strong>
          </article>
        </div>
      </section>

      <section className="panel">
        {notifications.length === 0 ? (
          <Empty description="当前没有系统通知，新的公告或通知到达后会实时显示在这里。" />
        ) : (
          <div className="notification-list">
            {notifications.map((item) => (
              <article key={item.id} className="notification-card">
                <div className="notification-top">
                  <span className={`priority-pill ${item.priority || 'normal'}`}>{item.priority || 'normal'}</span>
                  <span>{formatDateTime(item.createdAt)}</span>
                </div>
                <h3>{item.title}</h3>
                <p>{item.content}</p>
                <small>发送人：{item.senderName || '系统'}</small>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
