import { useCallback, useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, FormControl, MenuItem, Paper, Select,
  Switch, Table, TableBody, TableCell, TableHead, TableRow, Typography,
  Tooltip,
} from '@mui/material'
import { RestartAlt, SaveOutlined, LockOutlined } from '@mui/icons-material'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'
import { useFeatures, type FeatureItem } from '../context/FeaturesContext'
import GuideNote from '../components/GuideNote'
import AdminSubNav from '../components/AdminSubNav'

const ROLE_LABELS: Record<string, string> = {
  viewer: 'viewer · 只读', editor: 'editor · 复核', admin: 'admin · 管理',
}

type Draft = Record<string, FeatureItem>

export default function FeatureFlagsPage(): ReactElement {
  const { reload } = useFeatures()
  const [draft, setDraft] = useState<Draft>({})
  const [original, setOriginal] = useState<Draft>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const load = useCallback(async () => {
    const response = await api.get('/api/v1/admin/features')
    const items: FeatureItem[] = response.data.data.items
    const map: Draft = Object.fromEntries(items.map((item) => [item.module_key, item]))
    setDraft(map)
    setOriginal(map)
  }, [])

  useEffect(() => { void load().catch(() => setError('功能配置加载失败（需要 admin 权限）')) }, [load])

  const patch = (key: string, change: Partial<FeatureItem>) => {
    setDraft((prev) => ({ ...prev, [key]: { ...prev[key], ...change } }))
    setSuccess('')
  }

  const dirtyKeys = Object.keys(draft).filter((key) => {
    const a = draft[key], b = original[key]
    return !b || a.visible !== b.visible || a.public !== b.public ||
      a.log_access !== b.log_access || a.required_role !== b.required_role ||
      a.sort_order !== b.sort_order
  })

  const save = async () => {
    setBusy(true)
    setError('')
    setSuccess('')
    try {
      await api.post('/api/v1/admin/features', {
        items: dirtyKeys.map((key) => ({
          module_key: key,
          visible: draft[key].visible,
          public: draft[key].public,
          log_access: draft[key].log_access,
          required_role: draft[key].required_role,
          sort_order: draft[key].sort_order,
        })),
      })
      await load()
      await reload()
      setSuccess(`已保存 ${dirtyKeys.length} 项配置，导航与鉴权即时生效`)
    } catch (err: unknown) {
      setError(describeApiError(err, '保存失败'))
    } finally {
      setBusy(false)
    }
  }

  const reset = async () => {
    setBusy(true)
    setError('')
    try {
      await api.post('/api/v1/admin/features/reset')
      await load()
      await reload()
      setSuccess('已恢复默认模块配置')
    } catch {
      setError('恢复失败')
    } finally {
      setBusy(false)
    }
  }

  const setPublicBundle = () => {
    setDraft((prev) => {
      const next = { ...prev }
      Object.values(next).forEach((item) => {
        if (['archive', 'research'].includes(item.group) && item.required_role === 'viewer') {
          next[item.module_key] = { ...item, public: true, visible: true }
        }
      })
      return next
    })
    setSuccess('')
  }

  const ordered = Object.values(draft).sort(
    (a, b) => a.group.localeCompare(b.group) || a.sort_order - b.sort_order,
  )
  const groups: { key: 'app' | 'admin'; title: string; caption: string }[] = [
    { key: 'app', title: '应用功能', caption: '资料检索、事件、人物、图谱、复核与外观' },
    { key: 'admin', title: '管理功能', caption: '同步对账、功能开关、访问日志' },
  ]

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2, flexWrap: 'wrap' }}>
        <Typography variant="h1">功能开关</Typography>
        <Typography variant="body2" color="text.secondary">
          控制各模块的可见性、免登录公开范围与访问日志；保存后立即生效，无需重新构建前端
        </Typography>
      </Box>
      <AdminSubNav />
      <GuideNote items={[
        '前端路由守卫与侧栏导航都以 GET /api/v1/features 返回的模块可见性为唯一事实来源，修改后立即生效，无需重新构建前端。',
        'visible 控制是否显示，public 控制免登录访问，required_role 控制角色门槛；实际可见性取各条件交集，关闭模块后对应用户看到「功能未开放」。',
        'path、module_group、sort_order 等结构性字段由后端 ensure_defaults() 维护，管理员开关状态会保留；「恢复默认」只重置开关，不删除字段。',
        '所有变更写入审计日志，可在「访问日志」页查看操作轨迹。',
      ]} />

      {error && <Alert severity="error">{error}</Alert>}
      {success && <Alert severity="success">{success}</Alert>}
      <Alert severity="info">
        安全约束：仅「应用功能」中最低角色为 viewer 的模块可设为免登录公开；受保护模块（附件图片、功能开关本身）
        不可隐藏，以免正文图片失效或管理员失去恢复入口。公开「资料检索」时建议同时公开「资料详情」，否则检索结果无法打开。
      </Alert>

      <Paper sx={{ p: 2, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
        <Button variant="contained" startIcon={<SaveOutlined />} disabled={busy || !dirtyKeys.length} onClick={() => void save()}>
          保存变更{dirtyKeys.length ? `（${dirtyKeys.length}）` : ''}
        </Button>
        <Button variant="outlined" onClick={setPublicBundle} disabled={busy}>一键开放只读资料</Button>
        <Button variant="outlined" color="warning" startIcon={<RestartAlt />} disabled={busy} onClick={() => void reset()}>恢复默认</Button>
        <Chip size="small" variant="outlined" label={`共 ${ordered.length} 个模块`} />
        {dirtyKeys.length > 0 && <Chip size="small" color="warning" label="有未保存变更" />}
      </Paper>

      {groups.map((group) => {
        const rows = ordered.filter((item) => item.group === group.key)
        if (!rows.length) return null
        return (
          <Paper key={group.key} sx={{ overflowX: 'auto' }}>
            <Box sx={{ px: 2, py: 1.5 }}>
              <Typography variant="h5">{group.title}</Typography>
              <Typography variant="caption" color="text.secondary">{group.caption}</Typography>
            </Box>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>模块</TableCell>
                  <TableCell>导航路径</TableCell>
                  <TableCell>最低角色</TableCell>
                  <TableCell align="center">可见</TableCell>
                  <TableCell align="center">免登录公开</TableCell>
                  <TableCell align="center">记录日志</TableCell>
                  <TableCell>说明</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((item) => (
                  <TableRow key={item.module_key} hover>
                    <TableCell>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.7 }}>
                        <Typography variant="body2" sx={{ fontWeight: 600 }}>{item.label}</Typography>
                        {item.locked && (
                          <Tooltip title="受保护模块：不可隐藏"><LockOutlined sx={{ fontSize: 14, color: 'text.secondary' }} /></Tooltip>
                        )}
                      </Box>
                      <Typography variant="caption" color="text.secondary">{item.module_key}</Typography>
                    </TableCell>
                    <TableCell><Typography variant="caption" sx={{ fontFamily: 'monospace' }}>{item.path || '—'}</Typography></TableCell>
                    <TableCell>
                      <FormControl size="small" sx={{ minWidth: 132 }}>
                        <Select
                          value={item.required_role}
                          disabled={item.locked}
                          onChange={(e) => patch(item.module_key, { required_role: e.target.value })}
                        >
                          {Object.entries(ROLE_LABELS).map(([value, label]) => (
                            <MenuItem key={value} value={value}>{label}</MenuItem>
                          ))}
                        </Select>
                      </FormControl>
                    </TableCell>
                    <TableCell align="center">
                      <Switch
                        size="small" checked={item.visible} disabled={item.locked}
                        onChange={(e) => patch(item.module_key, { visible: e.target.checked })}
                      />
                    </TableCell>
                    <TableCell align="center">
                      <Switch
                        size="small" color="success" checked={item.public}
                        disabled={item.locked || item.group === 'admin' || item.required_role !== 'viewer'}
                        onChange={(e) => patch(item.module_key, { public: e.target.checked })}
                      />
                    </TableCell>
                    <TableCell align="center">
                      <Switch
                        size="small" checked={item.log_access}
                        onChange={(e) => patch(item.module_key, { log_access: e.target.checked })}
                      />
                    </TableCell>
                    <TableCell sx={{ maxWidth: 260 }}>
                      <Typography variant="caption" color="text.secondary">{item.description}</Typography>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Paper>
        )
      })}
      <Typography variant="caption" color="text.secondary">
        最近更新：{ordered.find((i) => i.updated_at)?.updated_at || '—'} · 由 {ordered.find((i) => i.updated_by)?.updated_by || 'system'} 写入
      </Typography>
    </Box>
  )
}
