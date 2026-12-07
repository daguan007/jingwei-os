import { useMemo, type ReactElement } from 'react'
import { Box, Chip } from '@mui/material'
import { useLocation, useNavigate } from 'react-router-dom'
import { useFeatures } from '../context/FeaturesContext'
import { orderAdminItems } from '../utils/adminNav'

/**
 * 管理功能同级导航条：数据驱动自 FeaturesContext.navItems，
 * 与侧栏共用 utils/adminNav.ts 的分组定义，自动高亮当前页。
 */
export default function AdminSubNav(): ReactElement | null {
  const navigate = useNavigate()
  const location = useLocation()
  const { navItems } = useFeatures()

  const items = useMemo(() => orderAdminItems(navItems.admin), [navItems])

  if (!items.length) return null

  const activePath = (() => {
    const matched = items
      .filter((item) => item.path && (
        location.pathname === item.path || location.pathname.startsWith(`${item.path}/`)
      ))
      .sort((a, b) => b.path.length - a.path.length)[0]
    return matched?.path || ''
  })()

  return (
    <Box sx={{ display: 'flex', gap: 0.8, flexWrap: 'wrap', alignItems: 'center' }}>
      {items.map((item) => (
        <Chip
          key={item.module_key}
          label={item.label}
          size="small"
          clickable
          variant={item.path === activePath ? 'filled' : 'outlined'}
          color={item.path === activePath ? 'primary' : 'default'}
          onClick={() => navigate(item.path)}
          sx={{ fontWeight: item.path === activePath ? 600 : 400 }}
        />
      ))}
    </Box>
  )
}
