import {
  createContext, useCallback, useContext, useEffect, useMemo, useState,
  type ReactNode,
} from 'react'
import { useSelector } from 'react-redux'
import api from '../api/client'
import { store, type RootState } from '../store'

const FALLBACK_MODULES: Omit<FeatureItem, 'updated_by' | 'updated_at'>[] = [
  { module_key: 'search', label: '资料检索', group: 'archive', path: '/search', icon: 'search', visible: true, public: true, required_role: 'viewer', log_access: true, locked: false, sort_order: 10, description: '' },
  { module_key: 'events', label: '事件时间轴', group: 'archive', path: '/events', icon: 'event', visible: true, public: true, required_role: 'viewer', log_access: true, locked: false, sort_order: 20, description: '' },
  { module_key: 'persons', label: '人物索引', group: 'archive', path: '/persons', icon: 'person', visible: true, public: true, required_role: 'viewer', log_access: true, locked: false, sort_order: 30, description: '' },
  { module_key: 'graph', label: '关系图谱', group: 'archive', path: '/graph', icon: 'hub', visible: true, public: true, required_role: 'viewer', log_access: true, locked: false, sort_order: 40, description: '' },
  { module_key: 'review', label: '复核工作台', group: 'admin', path: '/review', icon: 'fact_check', visible: true, public: false, required_role: 'editor', log_access: true, locked: false, sort_order: 50, description: '' },
  { module_key: 'appearance', label: '外观设置', group: 'admin', path: '/appearance', icon: 'palette', visible: true, public: false, required_role: 'viewer', log_access: true, locked: false, sort_order: 70, description: '' },
  { module_key: 'admin_sync', label: '同步与对账', group: 'admin', path: '/admin', icon: 'sync', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 100, description: '' },
  { module_key: 'admin_features', label: '功能开关', group: 'admin', path: '/admin/features', icon: 'tune', visible: true, public: false, required_role: 'admin', log_access: true, locked: true, sort_order: 110, description: '' },
  { module_key: 'admin_access', label: '访问日志', group: 'admin', path: '/admin/access', icon: 'insights', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 120, description: '' },
  { module_key: 'admin_llm', label: '模型与摘要', group: 'admin', path: '/admin/llm', icon: 'smart_toy', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 130, description: '' },
  { module_key: 'admin_research', label: '研究报告管理', group: 'admin', path: '/admin/research', icon: 'menu_book', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 140, description: '' },
  { module_key: 'admin_security', label: '安全与反爬', group: 'admin', path: '/admin/security', icon: 'shield', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 150, description: '' },
  { module_key: 'admin_coverage', label: '摘要覆盖看板', group: 'admin', path: '/admin/summary-coverage', icon: 'pie_chart', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 160, description: '' },
  { module_key: 'admin_materials', label: '材料可见性', group: 'admin', path: '/admin/materials', icon: 'lock', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 170, description: '' },
  { module_key: 'admin_users', label: '用户管理', group: 'admin', path: '/admin/users', icon: 'people', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 180, description: '' },
  { module_key: 'reports', label: '全部报告', group: 'research', path: '/reports', icon: 'menu_book', visible: true, public: true, required_role: 'viewer', log_access: true, locked: false, sort_order: 10, description: '' },
  { module_key: 'feedback', label: '史料反馈', group: 'archive', path: '/me/feedback', icon: 'feedback', visible: true, public: false, required_role: 'viewer', log_access: true, locked: false, sort_order: 90, description: '' },
  { module_key: 'admin_feedback', label: '反馈管理', group: 'admin', path: '/admin/feedback', icon: 'feedback', visible: true, public: false, required_role: 'admin', log_access: true, locked: false, sort_order: 190, description: '' },
]

export interface FeatureItem {
  module_key: string
  label: string
  group: 'archive' | 'research' | 'admin'
  path: string
  icon: string
  visible: boolean
  public: boolean
  required_role: string
  log_access: boolean
  locked: boolean
  sort_order: number
  description: string
  updated_by?: string
  updated_at?: string
}

interface FeaturePayload {
  items: FeatureItem[]
  role: string
  authenticated: boolean
  username: string
}

interface FeaturesContextValue {
  features: FeatureItem[]
  role: string
  authenticated: boolean
  username: string
  loading: boolean
  error: string
  reload: () => Promise<void>
  getFeature: (key: string) => FeatureItem | undefined
  navItems: Record<'archive' | 'research' | 'admin', FeatureItem[]>
  defaultPath: string
}

const FeaturesContext = createContext<FeaturesContextValue | null>(null)

export function FeaturesProvider({ children }: { children: ReactNode }) {
  const authenticated = useSelector((state: RootState) => state.auth.authenticated)
  const role = useSelector((state: RootState) => state.auth.role)
  const [payload, setPayload] = useState<FeaturePayload>({
    items: [], role: 'anonymous', authenticated: false, username: '匿名访客',
  })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [categoryItems, setCategoryItems] = useState<FeatureItem[]>([])

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      const response = await api.get('/api/v1/features')
      setPayload(response.data.data as FeaturePayload)
      // 二级导航 = 研究分类；分类内容在列表页展示，不对单篇报告设导航项
      try {
        const categoryResponse = await api.get('/api/v1/research/categories')
        setCategoryItems(
          (categoryResponse.data.data.items as {
            slug: string; name: string; report_count: number
          }[]).map((item, index) => ({
            module_key: `category:${item.slug}`,
            label: `${item.name}（${item.report_count}）`,
            group: 'research',
            path: `/reports/category/${item.slug}`,
            icon: 'menu_book',
            visible: true, public: false, required_role: 'viewer',
            log_access: true, locked: false, sort_order: 20 + index,
            description: `${item.report_count} 篇研究报告`,
          })),
        )
      } catch {
        setCategoryItems([])
      }
      setError('')
    } catch {
      // 控制面故障时按本地角色给出静态导航；后端仍会做真实鉴权
      const state = store.getState().auth
      const localRole = state.role || 'anonymous'
      const rank = { anonymous: -1, viewer: 0, editor: 1, admin: 2 }
      const level = rank[localRole as keyof typeof rank] ?? -1
      setPayload({
        items: FALLBACK_MODULES.filter(
          (item) => level >= rank[item.required_role as keyof typeof rank]
        ).map((item) => ({ ...item, updated_by: 'fallback', updated_at: '' })),
        role: localRole,
        authenticated: state.authenticated,
        username: state.username || '匿名访客',
      })
      setError('功能配置加载失败，已按本地角色显示默认导航')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void reload() }, [reload, authenticated, role])

  const value = useMemo<FeaturesContextValue>(() => {
    const items = [...payload.items].sort((a, b) => a.sort_order - b.sort_order)
    const withPath = items.filter((i) => i.path)
    const archive = withPath.filter((i) => i.group === 'archive')
    const researchBase = withPath.filter((i) => i.group === 'research')
    const moduleVisible = items.some(
      (i) => i.module_key === 'reports' && i.visible,
    )
    const research = moduleVisible
      ? [...researchBase, ...categoryItems].sort((a, b) => a.sort_order - b.sort_order)
      : []
    const admin = withPath.filter((i) => i.group === 'admin')
    const first = archive[0] || research[0] || admin[0]
    return {
      features: items,
      role: payload.role,
      authenticated: payload.authenticated,
      username: payload.username,
      loading,
      error,
      reload,
      getFeature: (key: string) => items.find((i) => i.module_key === key),
      navItems: { archive, research, admin },
      defaultPath: first?.path || '/login',
    }
  }, [payload, loading, error, reload, categoryItems])

  return <FeaturesContext.Provider value={value}>{children}</FeaturesContext.Provider>
}

export function useFeatures(): FeaturesContextValue {
  const ctx = useContext(FeaturesContext)
  if (!ctx) throw new Error('useFeatures 必须在 FeaturesProvider 内使用')
  return ctx
}
