import { useCallback, useEffect, useRef, useState, type MouseEvent, type ReactElement } from 'react'
import {
  AppBar, Box, Button, Chip, Collapse, Divider, Drawer, IconButton, List,
  ListItemButton, ListItemIcon, ListItemText, Toolbar, Tooltip, Typography,
} from '@mui/material'
import {
  ArticleOutlined, BadgeOutlined, ChevronLeft, DownloadOutlined, ExpandLess,
  ExpandMore, FactCheckOutlined, HubOutlined, ImageOutlined, InsightsOutlined,
  LoginOutlined, Logout, MenuBookOutlined, MenuOpenOutlined, FeedbackOutlined,
  LockOutlined, PaletteOutlined, PeopleAltOutlined, PersonOutlined,
  PieChartOutlined, SearchOutlined, ShieldOutlined, SmartToyOutlined,
  SyncOutlined, TimelineOutlined, TuneOutlined,
} from '@mui/icons-material' 
import { alpha } from '@mui/material/styles'
import type { Theme } from '@mui/material/styles'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useDispatch, useSelector } from 'react-redux'
import api from '../api/client'
import { clearAuth } from '../store/authSlice'
import { useFeatures, type FeatureItem } from '../context/FeaturesContext'
import { ADMIN_SECTIONS, adminSectionGroups } from '../utils/adminNav'
import ThemeSwitcher from './ThemeSwitcher'
import type { RootState } from '../store'

const MIN_WIDTH = 180
const MAX_WIDTH = 360
const DEFAULT_WIDTH = 236

const NAV_ICONS: Record<string, ReactElement> = {
  search: <SearchOutlined fontSize="small" />,
  article: <ArticleOutlined fontSize="small" />,
  event: <TimelineOutlined fontSize="small" />,
  person: <PersonOutlined fontSize="small" />,
  badge: <BadgeOutlined fontSize="small" />,
  hub: <HubOutlined fontSize="small" />,
  image: <ImageOutlined fontSize="small" />,
  feedback: <FeedbackOutlined fontSize="small" />,
  fact_check: <FactCheckOutlined fontSize="small" />,
  download: <DownloadOutlined fontSize="small" />,
  palette: <PaletteOutlined fontSize="small" />,
  sync: <SyncOutlined fontSize="small" />,
  tune: <TuneOutlined fontSize="small" />,
  insights: <InsightsOutlined fontSize="small" />,
  smart_toy: <SmartToyOutlined fontSize="small" />,
  menu_book: <MenuBookOutlined fontSize="small" />,
  shield: <ShieldOutlined fontSize="small" />,
  pie_chart: <PieChartOutlined fontSize="small" />,
  lock: <LockOutlined fontSize="small" />,
  people: <PeopleAltOutlined fontSize="small" />,
}

/** 一级导航分组底色：按 groupKey 取主题色，alpha 淡底兼容明暗主题。 */
type NavTone = 'primary' | 'secondary' | 'info'
const GROUP_TONES: Record<string, NavTone> = {
  'group:archive': 'primary',
  'group:research': 'secondary',
  'group:admin': 'info',
}
function groupToneSx(groupKey: string, theme: Theme) {
  const tone = GROUP_TONES[groupKey] || 'primary'
  const main = theme.palette[tone].main
  return {
    bgcolor: alpha(main, theme.palette.mode === 'dark' ? 0.14 : 0.09),
    color: main,
    '&:hover': { bgcolor: alpha(main, theme.palette.mode === 'dark' ? 0.22 : 0.15) },
  }
}

/** 折叠面板 id：percent-encode 保证中文与冒号安全且唯一。 */
function panelId(key: string): string {
  return `nav-panel-${encodeURIComponent(key)}`
}

function NavGroup({ title, groupKey, items, caption, activePath, collapsed, expanded, onToggle }: {
  title: string
  groupKey: string
  items: FeatureItem[]
  caption: string
  activePath: string
  collapsed: boolean
  expanded: Record<string, boolean>
  onToggle: (key: string) => void
}): ReactElement | null {
  const navigate = useNavigate()
  if (!items.length) return null
  const isExpanded = expanded[groupKey] !== false
  return (
    <Box sx={{ mb: collapsed ? 0.5 : 1 }}>
      {!collapsed && (
        <>
          <ListItemButton
            onClick={() => onToggle(groupKey)}
            aria-expanded={isExpanded}
            aria-controls={panelId(groupKey)}
            sx={(theme) => ({
              px: 1.6, py: 0.7, minHeight: 32, borderRadius: 1.5,
              ...groupToneSx(groupKey, theme),
            })}
          >
            <ListItemText
              primary={title}
              primaryTypographyProps={{
                variant: 'caption',
                sx: { color: 'inherit', letterSpacing: 1, fontWeight: 700 },
              }}
            />
            {isExpanded ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />}
          </ListItemButton>
          {isExpanded && (
            <Typography variant="caption" sx={{ px: 2, display: 'block', color: 'text.disabled', fontSize: 11, mb: 0.5 }}>
              {caption}
            </Typography>
          )}
        </>
      )}
      <Collapse in={collapsed || isExpanded} timeout={180} unmountOnExit>
        <Box id={panelId(groupKey)}>
          <List dense disablePadding>
            {items.map((item) => {
              const active = item.path === activePath
              const button = (
                <ListItemButton
                  key={item.module_key}
                  selected={active}
                  onClick={() => navigate(item.path)}
                  sx={{
                    mx: collapsed ? 0.8 : 1,
                    mb: 0.3,
                    borderRadius: 1.5,
                    justifyContent: collapsed ? 'center' : 'flex-start',
                    px: collapsed ? 1 : 1.5,
                    '&.Mui-selected': { bgcolor: 'action.selected' },
                  }}
                >
                  <ListItemIcon sx={{
                    minWidth: collapsed ? 0 : 32,
                    color: active ? 'primary.main' : 'text.secondary',
                  }}>
                    {NAV_ICONS[item.icon] || NAV_ICONS.article}
                  </ListItemIcon>
                  {!collapsed && (
                    <>
                      <ListItemText primary={item.label} primaryTypographyProps={{ fontSize: 13.5, noWrap: true }} />
                      {item.public && (
                        <Chip size="small" label="公开" sx={{ height: 18, fontSize: 10 }} color="success" variant="outlined" />
                      )}
                    </>
                  )}
                </ListItemButton>
              )
              return collapsed ? (
                <Tooltip key={item.module_key} title={item.label} placement="right">
                  <span>{button}</span>
                </Tooltip>
              ) : button
            })}
          </List>
        </Box>
      </Collapse>
    </Box>
  )
}

/** 管理功能分组导航：L1 整组折叠 + L2 子组折叠，行样式与主导航一致。 */
function SectionedNavGroup({ title, groupKey, caption, groups, activePath, collapsed, expanded, onToggle }: {
  title: string
  groupKey: string
  caption: string
  groups: { title: string; items: FeatureItem[] }[]
  activePath: string
  collapsed: boolean
  expanded: Record<string, boolean>
  onToggle: (key: string) => void
}): ReactElement | null {
  const navigate = useNavigate()
  if (!groups.length) return null
  const isExpanded = expanded[groupKey] !== false
  const renderRows = (items: FeatureItem[]) => (
    <List dense disablePadding>
      {items.map((item) => {
        const active = item.path === activePath
        const button = (
          <ListItemButton
            key={item.module_key}
            selected={active}
            onClick={() => navigate(item.path)}
            sx={{
              mx: collapsed ? 0.8 : 1,
              mb: 0.3,
              borderRadius: 1.5,
              justifyContent: collapsed ? 'center' : 'flex-start',
              px: collapsed ? 1 : 1.5,
              '&.Mui-selected': { bgcolor: 'action.selected' },
            }}
          >
            <ListItemIcon sx={{
              minWidth: collapsed ? 0 : 32,
              color: active ? 'primary.main' : 'text.secondary',
            }}>
              {NAV_ICONS[item.icon] || NAV_ICONS.article}
            </ListItemIcon>
            {!collapsed && (
              <>
                <ListItemText primary={item.label} primaryTypographyProps={{ fontSize: 13.5, noWrap: true }} />
                {item.public && (
                  <Chip size="small" label="公开" sx={{ height: 18, fontSize: 10 }} color="success" variant="outlined" />
                )}
              </>
            )}
          </ListItemButton>
        )
        return collapsed ? (
          <Tooltip key={item.module_key} title={item.label} placement="right">
            <span>{button}</span>
          </Tooltip>
        ) : button
      })}
    </List>
  )
  return (
    <Box sx={{ mb: collapsed ? 0.5 : 1 }}>
      {!collapsed && (
        <>
          <ListItemButton
            onClick={() => onToggle(groupKey)}
            aria-expanded={isExpanded}
            aria-controls={panelId(groupKey)}
            sx={(theme) => ({
              px: 1.6, py: 0.7, minHeight: 32, borderRadius: 1.5,
              ...groupToneSx(groupKey, theme),
            })}
          >
            <ListItemText
              primary={title}
              primaryTypographyProps={{
                variant: 'caption',
                sx: { color: 'inherit', letterSpacing: 1, fontWeight: 700 },
              }}
            />
            {isExpanded ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />}
          </ListItemButton>
          {isExpanded && (
            <Typography variant="caption" sx={{ px: 2, display: 'block', color: 'text.disabled', fontSize: 11, mb: 0.5 }}>
              {caption}
            </Typography>
          )}
        </>
      )}
      <Collapse in={collapsed || isExpanded} timeout={180} unmountOnExit>
        <Box id={panelId(groupKey)}>
          {groups.map((group) => {
            const sectionKey = `section:${group.title}`
            const sectionExpanded = expanded[sectionKey] !== false
            return (
              <Box key={group.title} sx={{ mb: 0.6 }}>
                {!collapsed && (
                  <ListItemButton
                    onClick={() => onToggle(sectionKey)}
                    aria-expanded={sectionExpanded}
                    aria-controls={panelId(sectionKey)}
                    sx={{ px: 2, py: 0.35, minHeight: 28, borderRadius: 1.5 }}
                  >
                    <ListItemText
                      primary={group.title}
                      primaryTypographyProps={{ variant: 'caption', sx: { color: 'primary.main', fontSize: 11 } }}
                    />
                    {sectionExpanded ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />}
                  </ListItemButton>
                )}
                <Collapse in={collapsed || sectionExpanded} timeout={180} unmountOnExit>
                  <Box id={panelId(sectionKey)}>{renderRows(group.items)}</Box>
                </Collapse>
              </Box>
            )
          })}
        </Box>
      </Collapse>
    </Box>
  )
}

export default function Layout(): ReactElement {
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const location = useLocation()
  const username = useSelector((state: RootState) => state.auth.username)
  const role = useSelector((state: RootState) => state.auth.role)
  const authenticated = useSelector((state: RootState) => state.auth.authenticated)
  const feedbackSubmitOnly = useSelector((state: RootState) => state.auth.feedbackSubmitOnly)
  const { navItems, features, error } = useFeatures()
  const visibleArchiveItems = feedbackSubmitOnly
    ? navItems.archive.filter((item) => item.module_key !== 'feedback')
    : navItems.archive

  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem('jingwei_sidebar_collapsed') === '1',
  )
  const [expanded, setExpanded] = useState<Record<string, boolean>>(() => {
    try {
      const raw = localStorage.getItem('jingwei_nav_expanded')
      return raw ? (JSON.parse(raw) as Record<string, boolean>) : {}
    } catch {
      return {}
    }
  })
  const toggleExpanded = useCallback((key: string) => {
    setExpanded((prev) => ({ ...prev, [key]: prev[key] === false }))
  }, [])
  useEffect(() => {
    localStorage.setItem('jingwei_nav_expanded', JSON.stringify(expanded))
  }, [expanded])
  const [width, setWidth] = useState(() => {
    const saved = Number(localStorage.getItem('jingwei_sidebar_width'))
    return Number.isFinite(saved) && saved >= MIN_WIDTH && saved <= MAX_WIDTH
      ? saved : DEFAULT_WIDTH
  })
  const widthRef = useRef(width)
  useEffect(() => { widthRef.current = width }, [width])

  const drawerWidth = collapsed ? 64 : width

  const toggleCollapsed = () => {
    const next = !collapsed
    setCollapsed(next)
    localStorage.setItem('jingwei_sidebar_collapsed', next ? '1' : '0')
  }

  const startResize = (event: MouseEvent<HTMLDivElement>) => {
    event.preventDefault()
    const startX = event.clientX
    const startWidth = widthRef.current
    const onMove = (ev: globalThis.MouseEvent) => {
      const next = Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, startWidth + ev.clientX - startX))
      widthRef.current = next
      setWidth(next)
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
      localStorage.setItem('jingwei_sidebar_width', String(widthRef.current))
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  // 精确/最长路径优先，避免 /admin 抢先匹配 /admin/features
  const current = features
    .filter((f) => f.path && (
      location.pathname === f.path || location.pathname.startsWith(`${f.path}/`)
    ))
    .sort((a, b) => b.path.length - a.path.length)[0]
  const activePath = current?.path || ''

  // 当前页所在分组自动展开，避免刷新或跳页后目标被折叠收起。
  useEffect(() => {
    if (!activePath || !current) return
    const groupKey = current.group === 'archive' ? 'group:archive'
      : current.group === 'research' ? 'group:research'
      : 'group:admin'
    setExpanded((prev) => {
      const updates: Record<string, boolean> = {}
      if (prev[groupKey] !== true) updates[groupKey] = true
      if (current.group === 'admin') {
        const section = ADMIN_SECTIONS.find((item) => item.keys.includes(current.module_key))
        const sectionKey = section ? `section:${section.title}` : ''
        if (sectionKey && prev[sectionKey] !== true) updates[sectionKey] = true
      }
      return Object.keys(updates).length ? { ...prev, ...updates } : prev
    })
  }, [activePath, current])

  const logout = async () => {
    try {
      if (authenticated) await api.post('/api/v1/auth/logout')
    } finally {
      dispatch(clearAuth())
      navigate('/login')
    }
  }

  return (
    <Box sx={{ display: 'flex', height: '100vh', overflow: 'hidden', bgcolor: 'background.default' }}>
      <Drawer
        variant="permanent"
        sx={{
          width: drawerWidth,
          flexShrink: 0,
          '& .MuiDrawer-paper': {
            width: drawerWidth,
            boxSizing: 'border-box',
            position: 'relative',
            bgcolor: 'background.paper',
            borderRight: '1px solid',
            borderColor: 'divider',
            display: 'flex',
            flexDirection: 'column',
            overflowX: 'hidden',
            transition: collapsed ? 'width .18s ease' : 'none',
          },
        }}
      >
        <Box sx={{
          px: collapsed ? 0.8 : 2, py: 2.2,
          display: 'flex', alignItems: 'center', gap: 1.2,
          justifyContent: collapsed ? 'center' : 'flex-start',
        }}>
          <Box sx={{ width: 9, height: 9, borderRadius: '50%', bgcolor: 'primary.main', boxShadow: '0 0 14px currentColor', flexShrink: 0 }} />
          {!collapsed && <Typography sx={{ fontWeight: 650, letterSpacing: 0.3, whiteSpace: 'nowrap' }}>校史经纬</Typography>}
        </Box>
        {!collapsed && (
          <Typography variant="caption" color="text.secondary" sx={{ px: 2, mt: -1.4, mb: 1, whiteSpace: 'nowrap' }}>
            Jingwei · 校史资料与事件关联知识平台
          </Typography>
        )}
        <Divider />
        <Box sx={{ flexGrow: 1, overflowY: 'auto', overflowX: 'hidden', py: 1.5 }}>
          {error && !collapsed && (
            <Typography variant="caption" color="warning.main" sx={{ px: 2, display: 'block', mb: 1 }}>
              {error}
            </Typography>
          )}
          <NavGroup title="档案检索" groupKey="group:archive" caption="原始资料的客观信息查阅" items={visibleArchiveItems} activePath={activePath} collapsed={collapsed} expanded={expanded} onToggle={toggleExpanded} />
          {navItems.research.length > 0 && <Divider sx={{ my: 1.5 }} />}
          <NavGroup title="研究报告" groupKey="group:research" caption="研究过程与结论 · 引文可回链原文" items={navItems.research} activePath={activePath} collapsed={collapsed} expanded={expanded} onToggle={toggleExpanded} />
          {navItems.admin.length > 0 && <Divider sx={{ my: 1.5 }} />}
          <SectionedNavGroup
            title="管理功能"
            groupKey="group:admin"
            caption="系统配置、复核与运维"
            groups={adminSectionGroups(navItems.admin)}
            activePath={activePath}
            collapsed={collapsed}
            expanded={expanded}
            onToggle={toggleExpanded}
          />
        </Box>
        <Divider />
        <Box sx={{
          px: collapsed ? 0.6 : 2, py: 1.2,
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          flexDirection: collapsed ? 'column' : 'row', gap: collapsed ? 0.5 : 0,
        }}>
          {!collapsed && <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>归档只读 · v1.1</Typography>}
          <ThemeSwitcher />
          <Tooltip title={collapsed ? '展开导航' : '收起导航'} placement="right">
            <IconButton size="small" onClick={toggleCollapsed} aria-label={collapsed ? '展开导航' : '收起导航'}>
              {collapsed
                ? <MenuOpenOutlined fontSize="small" />
                : <ChevronLeft fontSize="small" />}
            </IconButton>
          </Tooltip>
        </Box>
        {!collapsed && (
          <Tooltip title="拖拽调节导航宽度" placement="right">
            <Box
              onMouseDown={startResize}
              sx={{
                position: 'absolute', top: 0, right: 0, bottom: 0, width: 4,
                cursor: 'col-resize', zIndex: 2,
                '&:hover': { bgcolor: 'primary.main' },
              }}
            />
          </Tooltip>
        )}
      </Drawer>

      <Box component="main" sx={{
        flexGrow: 1, minWidth: 0, height: '100vh',
        display: 'flex', flexDirection: 'column', overflow: 'hidden',
      }}>
        <AppBar position="static" elevation={0} color="inherit" sx={{ flexShrink: 0 }}>
          <Toolbar variant="dense" sx={{ gap: 1.5 }}>
            <Typography variant="body2" sx={{ fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {current?.label || '校史经纬'}
            </Typography>
            {current?.public && !authenticated && (
              <Chip size="small" color="success" variant="outlined" label="免登录公开访问" />
            )}
            <Box sx={{ flexGrow: 1 }} />
            {authenticated ? (
              <>
                <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{username} · {role}</Typography>
                <Button size="small" startIcon={<Logout />} onClick={() => void logout()}>退出</Button>
              </>
            ) : (
              <>
                <Typography variant="caption" color="text.secondary">匿名访客</Typography>
                <Button size="small" startIcon={<LoginOutlined />} onClick={() => navigate('/login')}>登录</Button>
              </>
            )}
          </Toolbar>
        </AppBar>
        <Box sx={{
          flexGrow: 1, minHeight: 0, width: '100%',
          overflowY: 'auto', overflowX: 'hidden', p: 2.5,
        }}>
          <Outlet />
        </Box>
      </Box>
    </Box>
  )
}
