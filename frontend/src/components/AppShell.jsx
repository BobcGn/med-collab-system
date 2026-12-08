import { useEffect, useState } from 'react'
import { Button, Drawer, Layout, Menu, Tag } from 'antd'
import { MenuOutlined } from '@ant-design/icons'
import { authStore } from '../lib/auth'
import { getUnreadNotificationCount, systemNotificationEvents } from '../lib/systemNotifications'
import { normalizePath, useRouter } from '../lib/routeContext'
import { useAuthState } from '../hooks/useAuthState'
import {
  ADMIN_ROLE,
  CLINICAL_ROLES,
  RECEPTIONIST_ROLE,
} from '../lib/constants'
import { roleLabel } from '../lib/display'

export const RESEARCH_ENABLED = import.meta.env.VITE_RESEARCH_ENABLED === 'true'

const TOP_NAV_ITEMS = [
  { path: '/notifications', label: '消息通知' },
  { path: '/help', label: '帮助中心' },
  { path: '/profile', label: '个人中心' },
  { path: '/announcements', label: '系统公告' },
]

function buildSidebarItems({ isAdmin, role }) {
  const items = [
    { key: '/dashboard', label: '工作台' },
  ]

  if (RESEARCH_ENABLED && CLINICAL_ROLES.includes(role)) {
    items.push({ key: '/research/segmentation', label: '科研分割演示' })
  }

  if (isAdmin) {
    items.push({
      key: 'manage',
      label: '系统管理',
      children: [
        { key: '/manage/users', label: '用户管理' },
        { key: '/manage/hospitals', label: '医院科室管理' },
      ],
    })
  }

  if (isAdmin || role === RECEPTIONIST_ROLE) {
    items.push({ key: '/registration', label: '患者登记' })
  }

  items.push(
    {
      key: 'patients',
      label: '患者管理',
      children: [
        { key: '/patients', label: '患者管理' },
        { key: '/patients/list', label: '患者列表' },
      ],
    },
    { key: '/reports', label: '报表管理' },
  )

  if (CLINICAL_ROLES.includes(role)) {
    items.push({
      key: 'metric',
      label: 'Metric 管理',
      children: [
        { key: '/metric/images', label: '医学影像管理' },
        { key: '/metric/analyses', label: '分析结果管理' },
        { key: '/metric/reports', label: 'Metric 报表管理' },
      ],
    })
  }

  return items
}

export function ClockDisplay() {
  const [currentTime, setCurrentTime] = useState('')

  useEffect(() => {
    const tick = () => {
      const now = new Date()
      const year = now.getFullYear()
      const month = `${now.getMonth() + 1}`.padStart(2, '0')
      const day = `${now.getDate()}`.padStart(2, '0')
      const hours = `${now.getHours()}`.padStart(2, '0')
      const minutes = `${now.getMinutes()}`.padStart(2, '0')
      const seconds = `${now.getSeconds()}`.padStart(2, '0')
      setCurrentTime(`${year}-${month}-${day} ${hours}:${minutes}:${seconds}`)
    }

    tick()
    const timer = window.setInterval(tick, 1000)
    return () => window.clearInterval(timer)
  }, [])

  return (
    <div className="header-subinfo">
      <span className="header-subinfo-label">时间</span>
      <strong>{currentTime}</strong>
    </div>
  )
}

export default function AppShell({ children }) {
  const { location, navigate } = useRouter()
  const auth = useAuthState()
  const [notificationCount, setNotificationCount] = useState(getUnreadNotificationCount())
  const [isMobile, setIsMobile] = useState(() => (
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(max-width: 992px)').matches
      : false
  ))
  const [drawerOpen, setDrawerOpen] = useState(false)

  useEffect(() => {
    const syncNotificationCount = () => {
      setNotificationCount(getUnreadNotificationCount())
    }

    syncNotificationCount()

    window.addEventListener(systemNotificationEvents.update, syncNotificationCount)
    window.addEventListener('storage', syncNotificationCount)

    return () => {
      window.removeEventListener(systemNotificationEvents.update, syncNotificationCount)
      window.removeEventListener('storage', syncNotificationCount)
    }
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return undefined
    }

    const query = window.matchMedia('(max-width: 992px)')
    const handleChange = (event) => {
      setIsMobile(event.matches)
      if (!event.matches) {
        setDrawerOpen(false)
      }
    }

    query.addEventListener('change', handleChange)
    return () => query.removeEventListener('change', handleChange)
  }, [])

  useEffect(() => {
    setDrawerOpen(false)
  }, [location.pathname])

  const currentUser = auth.user
  const isAdmin = currentUser?.role === ADMIN_ROLE
  const departmentInfo = currentUser
    ? currentUser.hospitalName || currentUser.deptName
      ? `${currentUser.hospitalName || ''}${currentUser.hospitalName && currentUser.deptName ? ' - ' : ''}${currentUser.deptName || ''}`
      : currentUser.hospitalId || currentUser.deptCode
        ? `${currentUser.hospitalId || ''}${currentUser.hospitalId && currentUser.deptCode ? ' - ' : ''}${currentUser.deptCode || ''}`
        : currentUser.role === ADMIN_ROLE
          ? '系统管理员'
          : '未分配部门'
    : '未登录'

  const pathname = normalizePath(location.pathname)
  const sidebarItems = buildSidebarItems({ isAdmin, role: currentUser?.role })

  return (
    <Layout className="app-shell">
      <Layout.Header className="shell-header">
        <div className="header-brand">
          {isMobile ? (
            <Button
              className="shell-menu-toggle"
              type="text"
              aria-label="打开导航菜单"
              icon={<MenuOutlined />}
              onClick={() => setDrawerOpen(true)}
            />
          ) : null}
          <span className="header-brand-mark">医</span>
          <h1>医工协同创新平台</h1>
        </div>

        <Menu
          mode="horizontal"
          className="top-nav"
          selectedKeys={[pathname]}
          onClick={({ key }) => navigate(key)}
          items={TOP_NAV_ITEMS.map((item) => ({
            key: item.path,
            label: item.path === '/notifications' && notificationCount > 0
              ? (
                <span className="top-nav-label">
                  {item.label}
                  <Badge count={notificationCount} size="small" />
                </span>
              )
              : item.label,
          }))}
        />

        <div className="header-user">
          <div className="user-info">
            <strong>{currentUser?.fullName || '用户'}</strong>
            <Tag className="user-role-pill">{roleLabel(currentUser?.role)}</Tag>
          </div>
          <Button
            size="small"
            onClick={() => {
              authStore.clearAuth()
              navigate('/login', { replace: true })
            }}
          >
            退出
          </Button>
        </div>
      </Layout.Header>

      <div className="shell-header-subbar">
        <div className="header-subinfo">
          <span className="header-subinfo-label">部门</span>
          <strong>{departmentInfo}</strong>
        </div>
        <ClockDisplay />
      </div>

      <Layout className="shell-body">
        {isMobile ? (
          <Drawer
            title="导航"
            placement="left"
            size={260}
            open={drawerOpen}
            onClose={() => setDrawerOpen(false)}
            styles={{ body: { padding: 0 } }}
          >
            <Menu
              mode="inline"
              selectedKeys={[pathname]}
              defaultOpenKeys={['manage', 'patients', 'metric']}
              onClick={({ key }) => navigate(key)}
              items={sidebarItems}
            />
          </Drawer>
        ) : (
          <Layout.Sider
            className="shell-sidebar"
            width={240}
            theme="light"
            collapsible
            breakpoint="lg"
            collapsedWidth={64}
          >
            <Menu
              mode="inline"
              selectedKeys={[pathname]}
              defaultOpenKeys={['manage', 'patients', 'metric']}
              onClick={({ key }) => navigate(key)}
              items={sidebarItems}
            />
          </Layout.Sider>
        )}

        <Layout.Content className="shell-main">
          <div className="page-content">
            {children}
          </div>
        </Layout.Content>
      </Layout>
    </Layout>
  )
}
