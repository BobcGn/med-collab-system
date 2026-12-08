import {
  Suspense,
  lazy,
  useEffect,
  useState,
} from 'react'
import {
  Badge,
  Button,
  Drawer,
  Layout,
  Menu,
  Result,
  Space,
  Spin,
  Tag,
} from 'antd'
import { MenuOutlined } from '@ant-design/icons'

import './app.css'
import { authStore } from './lib/auth'
import {
  getUnreadNotificationCount,
  systemNotificationEvents,
} from './lib/systemNotifications'
import { RouterProvider, normalizePath, useRouter } from './lib/routeContext'
import { useAuthState } from './hooks/useAuthState'
import { ADMIN_ROLE, PUBLIC_PATHS } from './lib/constants'
import { roleLabel } from './lib/display'
import NotFoundPage from './pages/NotFoundPage'
import HelpCenterPage from './pages/HelpCenterPage'
import ReportManagePage from './pages/ReportManagePage'
import NotificationsPage from './pages/NotificationsPage'
import AnnouncementsPage from './pages/AnnouncementsPage'
import UserProfilePage from './pages/UserProfilePage'
import MedicalImageManagePage from './pages/MedicalImageManagePage'
import AnalysisResultManagePage from './pages/AnalysisResultManagePage'
import MetricReportManagePage from './pages/MetricReportManagePage'
import AnalysisResultDetailPage from './pages/AnalysisResultDetailPage'
import ReportListPage from './pages/ReportListPage'
import HospitalManagePage from './pages/HospitalManagePage'
import UserManagePage from './pages/UserManagePage'
import DashboardPage from './pages/DashboardPage'
import RegistrationPage from './pages/RegistrationPage'
import PatientListPage from './pages/PatientListPage'
import PatientManagePage from './pages/PatientManagePage'
import RegisterPage from './pages/RegisterPage'
import LoginPage from './pages/LoginPage'
import MedicalImageChatPage from './pages/MedicalImageChatPage'

const TOP_NAV_ITEMS = [
  { path: '/notifications', label: '消息通知' },
  { path: '/help', label: '帮助中心' },
  { path: '/profile', label: '个人中心' },
  { path: '/announcements', label: '系统公告' },
]

function App() {
  return (
    <RouterProvider>
      <AppRoot />
    </RouterProvider>
  )
}

function AppRoot() {
  const { location, navigate } = useRouter()
  const auth = useAuthState()
  const pathname = normalizePath(location.pathname)
  const searchParams = new URLSearchParams(location.search)
  const fullPath = `${pathname}${location.search}`
  const isPublicPath = PUBLIC_PATHS.has(pathname)

  let redirectTarget = ''
  if (pathname === '/home') {
    redirectTarget = '/dashboard'
  } else if (pathname === '/users') {
    redirectTarget = '/manage/users'
  } else if (!PUBLIC_PATHS.has(pathname) && pathname === '/') {
    redirectTarget = '/dashboard'
  }

  const route = resolveRoute(pathname)

  if (!redirectTarget && !isPublicPath && route.requiresAuth && !auth.isAuthenticated) {
    redirectTarget = `/login?redirect=${encodeURIComponent(fullPath)}`
  }

  if (!redirectTarget && isPublicPath && auth.isAuthenticated) {
    redirectTarget = '/dashboard'
  }

  const requiredRoles = route.requiredRole
    ? (Array.isArray(route.requiredRole) ? route.requiredRole : [route.requiredRole])
    : []
  const isForbidden = !redirectTarget
    && requiredRoles.length > 0
    && auth.isAuthenticated
    && !requiredRoles.includes(auth.user?.role)

  useEffect(() => {
    if (redirectTarget) {
      navigate(redirectTarget, { replace: true })
    }
  }, [navigate, redirectTarget])

  if (redirectTarget) {
    return null
  }

  if (isPublicPath) {
    if (pathname === '/login') {
      return <LoginPage redirectTo={searchParams.get('redirect') || ''} />
    }

    return <RegisterPage />
  }

  const PageComponent = route.component

  return (
    <AppShell>
      <Suspense fallback={<Spin className="state-block" />}>
        {isForbidden
          ? <ForbiddenPage key={fullPath} pathname={pathname} />
          : <PageComponent key={fullPath} />}
      </Suspense>
    </AppShell>
  )
}

const RESEARCH_ENABLED = import.meta.env.VITE_RESEARCH_ENABLED === 'true'

const LazyResearchPage = RESEARCH_ENABLED
  ? lazy(() => import('./pages/ResearchSegmentationPage.jsx'))
  : null

function resolveRoute(pathname) {
  const routes = {
    '/login': { title: '登录', component: LoginPage, requiresAuth: false },
    '/register': { title: '注册', component: RegisterPage, requiresAuth: false },
    '/': { title: '工作台', component: DashboardPage, requiresAuth: true },
    '/dashboard': { title: '工作台', component: DashboardPage, requiresAuth: true },
    '/profile': { title: '个人中心', component: UserProfilePage, requiresAuth: true },
    '/notifications': { title: '消息通知', component: NotificationsPage, requiresAuth: true },
    '/help': { title: '帮助中心', component: HelpCenterPage, requiresAuth: true },
    '/announcements': { title: '系统公告', component: AnnouncementsPage, requiresAuth: true },
    '/manage/users': { title: '用户管理', component: UserManagePage, requiresAuth: true, requiredRole: ADMIN_ROLE },
    '/manage/hospitals': { title: '医院科室管理', component: HospitalManagePage, requiresAuth: true, requiredRole: ADMIN_ROLE },
    '/patients': { title: '患者管理', component: PatientManagePage, requiresAuth: true },
    '/patients/list': { title: '患者列表', component: PatientListPage, requiresAuth: true },
    '/registration': {
      title: '患者登记',
      component: RegistrationPage,
      requiresAuth: true,
      requiredRole: ['receptionist', 'nurse', ADMIN_ROLE],
    },
    '/reports': { title: '报表管理', component: ReportManagePage, requiresAuth: true },
    ...(RESEARCH_ENABLED
      ? { '/research/segmentation': { title: '科研分割演示', component: LazyResearchPage, requiresAuth: true } }
      : {}),
    '/metric/images': { title: '医学影像管理', component: MedicalImageManagePage, requiresAuth: true },
    '/metric/images/chat': { title: '医学影像分析', component: MedicalImageChatPage, requiresAuth: true },
    '/metric/analyses': { title: '分析结果管理', component: AnalysisResultManagePage, requiresAuth: true },
    '/metric/analyses/detail': { title: '分析结果详情', component: AnalysisResultDetailPage, requiresAuth: true },
    '/metric/reports': { title: 'Metric 报表管理', component: MetricReportManagePage, requiresAuth: true },
    '/metric/reports/list': { title: '报表列表', component: ReportListPage, requiresAuth: true },
  }

  return routes[pathname] || {
    title: '未找到页面',
    component: NotFoundPage,
    requiresAuth: true,
  }
}

function buildSidebarItems({ isAdmin, role }) {
  const items = [
    { key: '/dashboard', label: '工作台' },
  ]

  if (RESEARCH_ENABLED) {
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

  if (role === 'receptionist' || role === 'nurse') {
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
    {
      key: 'metric',
      label: 'Metric 管理',
      children: [
        { key: '/metric/images', label: '医学影像管理' },
        { key: '/metric/analyses', label: '分析结果管理' },
        { key: '/metric/reports', label: 'Metric 报表管理' },
      ],
    },
  )

  return items
}

function ClockDisplay() {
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

function AppShell({ children }) {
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


function ForbiddenPage({ pathname }) {
  const { navigate } = useRouter()
  const auth = useAuthState()

  return (
    <Result
      status="403"
      title="无权访问该页面"
      subTitle={`当前角色（${roleLabel(auth.user?.role)}）没有访问 ${pathname || '该页面'} 的权限。`}
      extra={(
        <Space>
          <Button type="primary" onClick={() => navigate('/dashboard')}>返回工作台</Button>
          <Button onClick={() => navigate('/help')}>查看帮助</Button>
        </Space>
      )}
    />
  )
}

export default App
