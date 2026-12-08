import { Suspense, lazy, useEffect, useState } from 'react'
import { Spin } from 'antd'

import './app.css'
import { RouterProvider, normalizePath, useRouter } from './lib/routeContext'
import { useAuthState } from './hooks/useAuthState'
import {
  ADMIN_ROLE,
  CLINICAL_ROLES,
  PUBLIC_PATHS,
  RECEPTIONIST_ROLE,
} from './lib/constants'
import AppShell, { RESEARCH_ENABLED } from './components/AppShell'
import ForbiddenPage from './components/ForbiddenPage'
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

const LazyResearchPage = RESEARCH_ENABLED
  ? lazy(() => import('./pages/ResearchSegmentationPage.jsx'))
  : null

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
      requiredRole: [RECEPTIONIST_ROLE, ADMIN_ROLE],
    },
    '/reports': { title: '报表管理', component: ReportManagePage, requiresAuth: true },
    ...(RESEARCH_ENABLED
      ? {
        '/research/segmentation': {
          title: '科研分割演示',
          component: LazyResearchPage,
          requiresAuth: true,
          requiredRole: CLINICAL_ROLES,
        },
      }
      : {}),
    '/metric/images': { title: '医学影像管理', component: MedicalImageManagePage, requiresAuth: true, requiredRole: CLINICAL_ROLES },
    '/metric/images/chat': { title: '医学影像分析', component: MedicalImageChatPage, requiresAuth: true, requiredRole: CLINICAL_ROLES },
    '/metric/analyses': { title: '分析结果管理', component: AnalysisResultManagePage, requiresAuth: true, requiredRole: CLINICAL_ROLES },
    '/metric/analyses/detail': { title: '分析结果详情', component: AnalysisResultDetailPage, requiresAuth: true, requiredRole: CLINICAL_ROLES },
    '/metric/reports': { title: 'Metric 报表管理', component: MetricReportManagePage, requiresAuth: true, requiredRole: CLINICAL_ROLES },
    '/metric/reports/list': { title: '报表列表', component: ReportListPage, requiresAuth: true, requiredRole: CLINICAL_ROLES },
  }

  return routes[pathname] || {
    title: '未找到页面',
    component: NotFoundPage,
    requiresAuth: true,
  }
}

export default App
