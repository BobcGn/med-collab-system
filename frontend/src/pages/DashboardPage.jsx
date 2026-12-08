import { useEffect, useState } from 'react'
import { Alert, Button, Card, Empty, Spin, Statistic } from 'antd'
import { authApi, patientApi } from '../lib/api'
import { useRouter } from '../lib/routeContext'
import { useAuthState } from '../hooks/useAuthState'
import { useNotificationsSnapshot } from '../hooks/useNotificationsSnapshot'
import { parseCollectionResponse } from '../lib/collection'
import { roleLabel } from '../lib/display'
import { ADMIN_ROLE } from '../lib/constants'

export default function DashboardPage() {
  const { navigate } = useRouter()
  const auth = useAuthState()
  const isAdmin = auth.user?.role === ADMIN_ROLE
  const { notifications } = useNotificationsSnapshot()

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [summary, setSummary] = useState({ users: null, hospitals: null, patients: null })

  useEffect(() => {
    let cancelled = false

    const load = async () => {
      setLoading(true)
      setError('')
      const next = { users: null, hospitals: null, patients: null }
      const failures = []

      const tasks = [
        patientApi.getPatients({ page: 0, size: 1000 })
          .then((result) => {
            next.patients = Array.isArray(result) ? result.length : parseCollectionResponse(result, 'patients', 1000).total
          })
          .catch((err) => failures.push(err)),
      ]

      if (isAdmin) {
        tasks.push(
          authApi.getAllUsers({ page: 0, size: 1000 })
            .then((result) => {
              next.users = Array.isArray(result) ? result.length : parseCollectionResponse(result, 'users', 1000).total
            })
            .catch((err) => failures.push(err)),
          authApi.getAllHospitals()
            .then((result) => {
              next.hospitals = Array.isArray(result) ? result.length : 0
            })
            .catch((err) => failures.push(err)),
        )
      }

      await Promise.all(tasks)

      if (cancelled) {
        return
      }

      setSummary(next)
      if (failures.length) {
        setError(failures[0]?.message || '部分统计数据加载失败')
      }
      setLoading(false)
    }

    load()

    return () => {
      cancelled = true
    }
  }, [isAdmin])

  const statCards = isAdmin
    ? [
      { label: '总用户数', value: summary.users },
      { label: '医院数量', value: summary.hospitals },
      { label: '患者总数', value: summary.patients },
      { label: '未读通知', value: notifications.filter((item) => !item.read).length },
    ]
    : [
      { label: '患者总数', value: summary.patients },
      { label: '未读通知', value: notifications.filter((item) => !item.read).length },
      { label: '系统通知', value: notifications.length },
    ]

  const recentActivities = notifications.slice(0, 5).map(
    (item) => item.title || item.content || item.message || '系统消息',
  )

  const adminQuickActions = [
    { label: '用户管理', path: '/manage/users' },
    { label: '医院科室管理', path: '/manage/hospitals' },
    { label: '消息通知', path: '/notifications' },
    { label: '系统公告', path: '/announcements' },
  ]

  const userQuickActions = [
    { label: '患者管理', path: '/patients' },
    { label: '患者列表', path: '/patients/list' },
    { label: '医学影像管理', path: '/metric/images' },
    { label: 'Metric 报表管理', path: '/metric/reports' },
  ]

  return (
    <div className="page-grid">
      <Card title={isAdmin ? '管理员工作台' : `${roleLabel(auth.user?.role)}工作台`}>
        {error ? <Alert className="state-block" type="warning" showIcon title={error} /> : null}

        <Spin spinning={loading}>
          <div className="stats-grid">
            {statCards.map((item) => (
              <Card key={item.label} size="small" className="stat-card" variant="outlined">
                <Statistic
                  title={item.label}
                  value={item.value == null ? '-' : item.value}
                />
              </Card>
            ))}
          </div>
        </Spin>
      </Card>

      <div className="dashboard-columns">
        <Card title="最近动态">
          {recentActivities.length === 0 ? (
            <Empty description="暂无近期系统消息" />
          ) : (
            <ul className="activity-list">
              {recentActivities.map((activity, index) => (
                <li key={`${activity}-${index}`}>{activity}</li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="快捷操作">
          <div className="quick-actions">
            {(isAdmin ? adminQuickActions : userQuickActions).map((item) => (
              <Button key={item.path} className="quick-action-card" onClick={() => navigate(item.path)}>
                {item.label}
              </Button>
            ))}
          </div>
        </Card>
      </div>
    </div>
  )
}
