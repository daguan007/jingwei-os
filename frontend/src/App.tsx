import { useEffect, useState, type ReactElement } from 'react'
import {
  BrowserRouter, Link as RouterLink, Navigate, Route, Routes,
  useLocation, useNavigate, type Location,
} from 'react-router-dom'
import {
  Box, Button, CircularProgress, Dialog, IconButton, Paper, Typography,
} from '@mui/material'
import { Close, OpenInNew } from '@mui/icons-material'
import { useDispatch, useSelector } from 'react-redux'
import api from './api/client'
import { setIdentity } from './store/authSlice'
import Layout from './components/Layout'
import LoginPage from './pages/LoginPage'
import SearchPage from './pages/SearchPage'
import ArticlePage from './pages/ArticlePage'
import EventsPage from './pages/EventsPage'
import EventDetailPage from './pages/EventDetailPage'
import PersonsPage from './pages/PersonsPage'
import PersonDetailPage from './pages/PersonDetailPage'
import GraphPage from './pages/GraphPage'
import ReviewPage from './pages/ReviewPage'
import AdminPage from './pages/AdminPage'
import FeatureFlagsPage from './pages/FeatureFlagsPage'
import AccessLogsPage from './pages/AccessLogsPage'
import LlmPage from './pages/LlmPage'
import ReportsPage from './pages/ReportsPage'
import ReportDetailPage from './pages/ReportDetailPage'
import ResearchCategoryPage from './pages/ResearchCategoryPage'
import ResearchAdminPage from './pages/ResearchAdminPage'
import SecurityPage from './pages/SecurityPage'
import SummaryCoveragePage from './pages/SummaryCoveragePage'
import MaterialsPage from './pages/MaterialsPage'
import MyFeedbackPage from './pages/MyFeedbackPage'
import AdminFeedbackPage from './pages/AdminFeedbackPage'
import UsersPage from './pages/UsersPage'
import AppearancePage from './pages/AppearancePage'
import { FeaturesProvider, useFeatures } from './context/FeaturesContext'
import ThemeSwitcher from './components/ThemeSwitcher'
import JobMonitorFab from './components/JobMonitorFab'
import { JobMonitorProvider } from './context/JobMonitorContext'
import type { RootState } from './store'

function LoadingScreen(): ReactElement {
  return (
    <Box sx={{ minHeight: '100vh', display: 'grid', placeItems: 'center' }}>
      <CircularProgress size={28} />
    </Box>
  )
}

function Unavailable({ module }: { module: string }): ReactElement {
  const { defaultPath } = useFeatures()
  return (
    <Box sx={{ display: 'grid', placeItems: 'center', py: 8 }}>
      <Paper sx={{ p: 4, maxWidth: 460, textAlign: 'center' }}>
        <Typography variant="h2" gutterBottom>功能未开放</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          模块「{module}」当前未对您的账号开放，或已被管理员关闭。
        </Typography>
        <Button component={RouterLink} to={defaultPath} variant="outlined">返回可用功能</Button>
      </Paper>
    </Box>
  )
}

/** 路由级守卫：可见性 + 免登录公开 + 角色，全部由后端 feature_flags 驱动。 */
function ModuleGuard({ module, children }: { module: string; children: ReactElement }): ReactElement {
  const { loading, error, getFeature, defaultPath } = useFeatures()
  const authenticated = useSelector((state: RootState) => state.auth.authenticated)
  const role = useSelector((state: RootState) => state.auth.role)
  const location = useLocation()

  if (loading) return <LoadingScreen />
  // 控制面短暂不可用时降级为原有登录态行为，避免整站白屏
  if (error && authenticated) {
    // 控制面故障时按本地角色做静态白名单，不返回全量放行
    const adminOnly = [
      'admin_sync', 'admin_features', 'admin_access', 'admin_llm', 'admin_research',
      'admin_security', 'admin_coverage', 'admin_materials', 'feedback', 'admin_feedback', 'admin_users',
      'review', 'appearance',
    ].includes(module)
    const editorOnly = ['export'].includes(module)
    const allowed =
      (!adminOnly || role === 'admin') &&
      (!editorOnly || role === 'editor' || role === 'admin')
    return allowed ? children : <Unavailable module={module} />
  }

  const feature = getFeature(module)
  if (!feature) {
    if (defaultPath === location.pathname) return <Unavailable module={module} />
    return <Navigate to={defaultPath} replace />
  }
  if (!authenticated && !feature.public) return <Navigate to="/login" replace />
  return children
}

function RootRedirect(): ReactElement {
  const { loading, error, features, defaultPath } = useFeatures()
  const authenticated = useSelector((state: RootState) => state.auth.authenticated)
  if (loading) return <LoadingScreen />
  if (authenticated) return <Navigate to={error ? '/search' : defaultPath} replace />
  const publicPath = features.find((f) => f.path && f.public)?.path
  return <Navigate to={publicPath || '/login'} replace />
}

/**
 * 全屏详情模态框。
 *
 * 采用 React Router 的 backgroundLocation 模式：列表页导航时把当前 location
 * 放进 state.background，底层列表继续保持挂载（筛选条件、页码、滚动位置不丢），
 * 详情路由只在本组件里以 Dialog 呈现。直接访问详情 URL 时没有 background，
 * 仍走普通独立页面，保留可分享的深链。
 */
function DetailModal(): ReactElement {
  const navigate = useNavigate()
  const close = () => navigate(-1)
  return (
    <Dialog
      open
      fullScreen
      onClose={close}
      PaperProps={{ sx: { bgcolor: 'background.default', backgroundImage: 'none' } }}
    >
      <Box sx={{ height: '100vh', display: 'flex', flexDirection: 'column' }}>
        <Box sx={{
          flexShrink: 0, display: 'flex', alignItems: 'center', gap: 1,
          px: 2, py: 0.8, borderBottom: '1px solid', borderColor: 'divider',
        }}>
          <Typography variant="body2" sx={{ fontWeight: 600, flexGrow: 1 }}>
            详情查看
          </Typography>
          <Typography variant="caption" color="text.secondary">
            关闭后返回原列表，筛选与滚动位置保持不变
          </Typography>
          <IconButton size="small" onClick={close} aria-label="关闭详情">
            <Close fontSize="small" />
          </IconButton>
        </Box>
        <Box sx={{ flexGrow: 1, minHeight: 0, overflowY: 'auto', overflowX: 'hidden', p: 2.5 }}>
          <Routes>
            <Route path="/article/:theme/:id" element={<ArticlePage modal />} />
            <Route path="/events/:id" element={<EventDetailPage modal />} />
            <Route path="/persons/:id" element={<PersonDetailPage modal />} />
          </Routes>
        </Box>
        <Box sx={{
          flexShrink: 0, px: 2, py: 0.8, borderTop: '1px solid', borderColor: 'divider',
          display: 'flex', justifyContent: 'flex-end',
        }}>
          <Button size="small" startIcon={<OpenInNew />} onClick={close}>返回列表</Button>
        </Box>
      </Box>
    </Dialog>
  )
}

function AppRoutes(): ReactElement {
  const location = useLocation()
  const feedbackSubmitOnly = useSelector((state: RootState) => state.auth.feedbackSubmitOnly)
  const background = (location.state as { background?: Location } | null)?.background
  const isDetailPath = /^\/(article|events|persons)\/[^/]+/.test(location.pathname)

  return (
    <>
      <Routes location={background || location}>
        <Route path="/login" element={<><Box sx={{ position: 'fixed', top: 16, right: 16, zIndex: 10 }}><ThemeSwitcher /></Box><LoginPage /></>} />
        <Route element={<Layout />}>
          <Route path="/search" element={<ModuleGuard module="search"><SearchPage /></ModuleGuard>} />
          <Route path="/article/:theme/:id" element={<ModuleGuard module="article"><ArticlePage /></ModuleGuard>} />
          <Route path="/events" element={<ModuleGuard module="events"><EventsPage /></ModuleGuard>} />
          <Route path="/events/:id" element={<ModuleGuard module="events"><EventDetailPage /></ModuleGuard>} />
          <Route path="/persons" element={<ModuleGuard module="persons"><PersonsPage /></ModuleGuard>} />
          <Route path="/persons/:id" element={<ModuleGuard module="persons"><PersonDetailPage /></ModuleGuard>} />
          <Route path="/graph" element={<ModuleGuard module="graph"><GraphPage /></ModuleGuard>} />
          <Route path="/reports" element={<ModuleGuard module="reports"><ReportsPage /></ModuleGuard>} />
          <Route path="/reports/category/:slug" element={<ModuleGuard module="reports"><ResearchCategoryPage /></ModuleGuard>} />
          <Route path="/reports/:slug" element={<ModuleGuard module="reports"><ReportDetailPage /></ModuleGuard>} />
          <Route path="/review" element={<ModuleGuard module="review"><ReviewPage /></ModuleGuard>} />
          <Route path="/appearance" element={<ModuleGuard module="appearance"><AppearancePage /></ModuleGuard>} />
          <Route path="/admin" element={<ModuleGuard module="admin_sync"><AdminPage /></ModuleGuard>} />
          <Route path="/admin/features" element={<ModuleGuard module="admin_features"><FeatureFlagsPage /></ModuleGuard>} />
          <Route path="/admin/access" element={<ModuleGuard module="admin_access"><AccessLogsPage /></ModuleGuard>} />
          <Route path="/admin/llm" element={<ModuleGuard module="admin_llm"><LlmPage /></ModuleGuard>} />
          <Route path="/admin/research" element={<ModuleGuard module="admin_research"><ResearchAdminPage /></ModuleGuard>} />
          <Route path="/admin/security" element={<ModuleGuard module="admin_security"><SecurityPage /></ModuleGuard>} />
          <Route path="/admin/summary-coverage" element={<ModuleGuard module="admin_coverage"><SummaryCoveragePage /></ModuleGuard>} />
          <Route path="/admin/materials" element={<ModuleGuard module="admin_materials"><MaterialsPage /></ModuleGuard>} />
          <Route path="/me/feedback" element={feedbackSubmitOnly ? <Navigate to="/" replace /> : <ModuleGuard module="feedback"><MyFeedbackPage /></ModuleGuard>} />
          <Route path="/admin/feedback" element={<ModuleGuard module="admin_feedback"><AdminFeedbackPage /></ModuleGuard>} />
          <Route path="/admin/users" element={<ModuleGuard module="admin_users"><UsersPage /></ModuleGuard>} />
        </Route>
        <Route path="*" element={<RootRedirect />} />
      </Routes>
      {background && isDetailPath && <DetailModal />}
    </>
  )
}

/** 刷新页面后从 HttpOnly Cookie 恢复会话（不读取令牌本身）。 */
function SessionBootstrap(): ReactElement {
  const dispatch = useDispatch()
  const [ready, setReady] = useState(false)

  useEffect(() => {
    api.get('/api/v1/auth/me')
      .then((response) => {
        dispatch(setIdentity(response.data.data))
      })
      .catch(() => undefined)
      .finally(() => setReady(true))
  }, [dispatch])

  if (!ready) return <LoadingScreen />
  return <AppRoutes />
}

export default function App(): ReactElement {
  return (
    <BrowserRouter>
      <FeaturesProvider>
        <JobMonitorProvider>
          <SessionBootstrap />
          <JobMonitorFab />
        </JobMonitorProvider>
      </FeaturesProvider>
    </BrowserRouter>
  )
}
