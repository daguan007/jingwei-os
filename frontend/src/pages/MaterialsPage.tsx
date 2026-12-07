import { useCallback, useEffect, useState, type ReactElement } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Checkbox,
  Chip, Drawer, FormControl, FormControlLabel, InputLabel, MenuItem, Paper, Select,
  Table, TableBody, TableCell, TableHead, TablePagination, TableRow, TextField,
  Typography,
} from '@mui/material'
import { ExpandMore } from '@mui/icons-material'
import api from '../api/client'
import GuideNote from '../components/GuideNote'

interface VisibilityCounts {
  public: number
  authenticated: number
  restricted: number
  hidden: number
}

interface ThemeStructure {
  theme: string
  name: string
  total: number
  first_date: string | null
  last_date: string | null
  with_attach: number
  errors: number
  sources: number
  visibility: VisibilityCounts
  theme_visible: boolean
  theme_note: string
}

interface StructureData {
  total: number
  visibility_totals: VisibilityCounts
  themes: ThemeStructure[]
  levels: string[]
}

interface DocumentItem {
  theme: string
  article_id: number
  title: string
  publish_time?: string
  visibility: string
  theme_visible: boolean
  visibility_note: string
  allowed_users: string[]
  updated_at: string
  updated_by: string
}

interface UserItem { user_id: string; username: string; role: string }

const LEVEL_LABEL: Record<string, string> = {
  public: '公开', authenticated: '登录可见', restricted: '指定人可见', hidden: '不可见',
}

const NOTES = [
  '可见性元数据保存在衍生库 events.sqlite3，原始主题库保持只读；主题与单条材料缺省均为“公开”，未登录也可浏览。',
  '主题不可见是硬闸门：该主题下所有单条设置都不生效；主题可见时才按单条设置判断。',
  '“指定人可见”按用户 ID 精确匹配；管理员始终可查看全部材料。研究报告引述照常显示，点击引述进入原文时才按此规则拦截。',
  '批量操作默认合并：只修改已填写的字段；指定用户默认追加，勾选“覆盖”后才替换。',
]

function keyOf(item: DocumentItem): string {
  return `${item.theme}:${item.article_id}`
}

function userLabel(id: string, users: UserItem[]): string {
  return users.find((user) => user.user_id === id)?.username || id
}

export default function MaterialsPage(): ReactElement {
  const [structure, setStructure] = useState<StructureData | null>(null)
  const [users, setUsers] = useState<UserItem[]>([])
  const [items, setItems] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [size, setSize] = useState(50)
  const [theme, setTheme] = useState('')
  const [visibility, setVisibility] = useState('')
  const [keyword, setKeyword] = useState('')
  const [onlyConfigured, setOnlyConfigured] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [batchVisibility, setBatchVisibility] = useState('')
  const [batchNote, setBatchNote] = useState('')
  const [batchUsers, setBatchUsers] = useState<string[]>([])
  const [overwriteUsers, setOverwriteUsers] = useState(false)
  const [drawerItem, setDrawerItem] = useState<DocumentItem | null>(null)
  const [drawerVisibility, setDrawerVisibility] = useState('authenticated')
  const [drawerNote, setDrawerNote] = useState('')
  const [drawerUsers, setDrawerUsers] = useState<string[]>([])
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [themeDraft, setThemeDraft] = useState<Record<string, { visible: boolean; note: string }>>({})
  const [themeApplyRow, setThemeApplyRow] = useState<ThemeStructure | null>(null)
  const [themeApplyVisibility, setThemeApplyVisibility] = useState('public')
  const [themeApplyUsers, setThemeApplyUsers] = useState<string[]>([])
  const [themeApplyNote, setThemeApplyNote] = useState('')
  const [themeApplyOverwrite, setThemeApplyOverwrite] = useState(false)

  const loadStructure = useCallback(async () => {
    try {
      const [s, u] = await Promise.all([
        api.get('/api/v1/admin/materials/structure'),
        api.get('/api/v1/admin/materials/users'),
      ])
      setStructure(s.data.data)
      setUsers(u.data.data.items)
    } catch {
      setError('材料结构加载失败（需要 admin 权限）')
    }
  }, [])

  const loadDocuments = useCallback(async () => {
    setBusy(true)
    try {
      const response = await api.get('/api/v1/admin/materials/documents', {
        params: {
          theme, visibility, keyword, only_configured: onlyConfigured,
          page: page + 1, size,
        },
      })
      setItems(response.data.data.items)
      setTotal(response.data.data.total)
      setSelected(new Set())
    } catch {
      setError('材料清单加载失败')
    } finally {
      setBusy(false)
    }
  }, [theme, visibility, keyword, onlyConfigured, page, size])

  useEffect(() => { void loadStructure() }, [loadStructure])
  useEffect(() => { void loadDocuments() }, [loadDocuments])

  const saveTheme = async (row: ThemeStructure) => {
    const draft = themeDraft[row.theme] || {
      visible: row.theme_visible, note: row.theme_note || '',
    }
    try {
      await api.post('/api/v1/admin/materials/theme-visibility', {
        theme: row.theme, visible: draft.visible, note: draft.note,
      })
      setMessage('主题可见性已保存')
      await Promise.all([loadStructure(), loadDocuments()])
    } catch {
      setError('主题可见性保存失败')
    }
  }

  const openThemeApply = (row: ThemeStructure) => {
    setThemeApplyRow(row)
    setThemeApplyVisibility('public')
    setThemeApplyUsers([])
    setThemeApplyNote('')
    setThemeApplyOverwrite(false)
  }

  const saveThemeApply = async () => {
    if (!themeApplyRow) return
    try {
      const response = await api.post('/api/v1/admin/materials/visibility/theme-apply', {
        theme: themeApplyRow.theme, visibility: themeApplyVisibility,
        note: themeApplyNote || null,
        user_ids: themeApplyUsers.length ? themeApplyUsers : null,
        overwrite_users: themeApplyOverwrite,
      })
      setMessage(`已统一设置 ${response.data.data.changed} 条材料`)
      setThemeApplyRow(null)
      await Promise.all([loadDocuments(), loadStructure()])
    } catch {
      setError('主题统一设置失败')
    }
  }

  const openDrawer = (item: DocumentItem) => {
    setDrawerItem(item)
    setDrawerVisibility(item.visibility || 'public')
    setDrawerNote(item.visibility_note || '')
    setDrawerUsers(item.allowed_users || [])
  }

  const saveSingle = async () => {
    if (!drawerItem) return
    try {
      await api.post('/api/v1/admin/materials/visibility', {
        theme: drawerItem.theme, article_id: drawerItem.article_id,
        visibility: drawerVisibility, note: drawerNote, user_ids: drawerUsers,
      })
      setMessage('单份可见性已保存')
      setDrawerItem(null)
      await Promise.all([loadDocuments(), loadStructure()])
    } catch {
      setError('单份可见性保存失败')
    }
  }

  const selectedItems = items.filter((item) => selected.has(keyOf(item)))
  const hasHiddenTheme = selectedItems.some((item) => item.theme_visible === false)

  const applyBatch = async () => {
    if (!selected.size || hasHiddenTheme) return
    if (!batchVisibility && !batchNote && !batchUsers.length) {
      setError('请至少填写一项批量变更内容')
      return
    }
    try {
      const keys = items
        .filter((item) => selected.has(keyOf(item)))
        .map((item) => ({ theme: item.theme, article_id: item.article_id }))
      await api.post('/api/v1/admin/materials/visibility/apply', {
        keys, visibility: batchVisibility || null,
        note: batchNote || null, user_ids: batchUsers.length ? batchUsers : null,
        overwrite_users: overwriteUsers,
      })
      setMessage(`已应用到 ${keys.length} 条材料`)
      setSelected(new Set())
      setBatchVisibility(''); setBatchNote(''); setBatchUsers([]); setOverwriteUsers(false)
      await Promise.all([loadDocuments(), loadStructure()])
    } catch {
      setError('批量应用失败')
    }
  }

  const toggleAll = () => {
    const keys = items.map(keyOf)
    setSelected((prev) => {
      const next = new Set(prev)
      const allSelected = keys.every((key) => next.has(key))
      keys.forEach((key) => allSelected ? next.delete(key) : next.add(key))
      return next
    })
  }

  const userSelect = (value: string[], setValue: (next: string[]) => void, label = '指定用户') => (
    <FormControl size="small" sx={{ minWidth: 240 }}>
      <InputLabel>{label}</InputLabel>
      <Select
        multiple value={value} label={label}
        onChange={(e) => setValue(typeof e.target.value === 'string' ? e.target.value.split(',') : e.target.value)}
        renderValue={(chosen) => (chosen as string[]).map((id) => userLabel(id, users)).join('、')}
      >
        {users.map((user) => (
          <MenuItem key={user.user_id} value={user.user_id}>
            {user.username}（{user.role}）
          </MenuItem>
        ))}
      </Select>
    </FormControl>
  )

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Typography variant="h1">材料可见性</Typography>
      <GuideNote title="口径与约束" items={NOTES} />
      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}

      <Accordion defaultExpanded={false} disableGutters>
        <AccordionSummary expandIcon={<ExpandMore />}>
          <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
            <Typography variant="h5">各主题库材料结构</Typography>
            {structure && <Chip size="small" variant="outlined" label={`总材料 ${structure.total.toLocaleString()}`} />}
          </Box>
        </AccordionSummary>
        <AccordionDetails sx={{ overflowX: 'auto' }}>
          {structure && (
            <Table size="small">
              <TableHead><TableRow>
                <TableCell>主题</TableCell><TableCell>材料数</TableCell><TableCell>年份跨度</TableCell>
                <TableCell>有附件</TableCell><TableCell>来源数</TableCell><TableCell>主题状态</TableCell>
                {structure.levels.map((level) => <TableCell key={level}>{LEVEL_LABEL[level] || level}</TableCell>)}
              </TableRow></TableHead>
              <TableBody>
                {structure.themes.map((row) => (
                  <TableRow key={row.theme}>
                    <TableCell>{row.name}</TableCell><TableCell>{row.total.toLocaleString()}</TableCell>
                    <TableCell>{row.first_date || '—'} ~ {row.last_date || '—'}</TableCell>
                    <TableCell>{row.with_attach.toLocaleString()}</TableCell><TableCell>{row.sources}</TableCell>
                    <TableCell>
                      <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }} onClick={(e) => e.stopPropagation()}>
                        <Select
                          size="small" value={themeDraft[row.theme]?.visible ?? row.theme_visible ? '1' : '0'}
                          onChange={(e) => setThemeDraft((prev) => ({
                            ...prev, [row.theme]: {
                              visible: e.target.value === '1',
                              note: prev[row.theme]?.note ?? row.theme_note ?? '',
                            },
                          }))}
                        >
                          <MenuItem value="1">可见</MenuItem><MenuItem value="0">不可见</MenuItem>
                        </Select>
                        <Button size="small" onClick={() => void saveTheme(row)}>保存</Button>
                        <Button size="small" onClick={() => openThemeApply(row)}>统一设置</Button>
                      </Box>
                    </TableCell>
                    {structure.levels.map((level) => (
                      <TableCell key={level}>{row.visibility[level as keyof VisibilityCounts] || 0}</TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </AccordionDetails>
      </Accordion>

      <Paper sx={{ p: 2, display: 'grid', gap: 1.5 }}>
        <Typography variant="h5">材料清单</Typography>
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
          <FormControl size="small" sx={{ minWidth: 180 }}>
            <InputLabel>主题</InputLabel>
            <Select value={theme} label="主题" onChange={(e) => { setTheme(e.target.value); setPage(0) }}>
              <MenuItem value="">全部主题</MenuItem>
              {(structure?.themes || []).map((row) => (
                <MenuItem key={row.theme} value={row.theme}>{row.name}</MenuItem>
              ))}
            </Select>
          </FormControl>
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>可见性</InputLabel>
            <Select value={visibility} label="可见性" onChange={(e) => { setVisibility(e.target.value); setPage(0) }}>
              <MenuItem value="">全部可见性</MenuItem>
              {(structure?.levels || []).map((level) => (
                <MenuItem key={level} value={level}>{LEVEL_LABEL[level] || level}</MenuItem>
              ))}
            </Select>
          </FormControl>
          <TextField label="标题/ID 关键字" size="small" value={keyword} onChange={(e) => { setKeyword(e.target.value); setPage(0) }} sx={{ minWidth: 220 }} />
          <FormControlLabel control={<Checkbox checked={onlyConfigured} onChange={(e) => { setOnlyConfigured(e.target.checked); setPage(0) }} />} label="仅看已配置" />
          <Button size="small" onClick={() => void loadDocuments()}>刷新</Button>
        </Box>

        <Table size="small" sx={{ minWidth: 900 }}>
          <TableHead><TableRow>
            <TableCell padding="checkbox">
              <Checkbox
                checked={items.length > 0 && items.every((item) => selected.has(keyOf(item)))}
                indeterminate={items.some((item) => selected.has(keyOf(item))) && !items.every((item) => selected.has(keyOf(item)))}
                onChange={toggleAll}
              />
            </TableCell>
            <TableCell>主题</TableCell><TableCell>ID</TableCell><TableCell>标题</TableCell>
            <TableCell>可见性</TableCell><TableCell>生效状态</TableCell><TableCell>指定用户</TableCell><TableCell>原因</TableCell><TableCell>操作</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {items.map((item) => (
              <TableRow key={keyOf(item)} hover selected={selected.has(keyOf(item))}>
                <TableCell padding="checkbox">
                  <Checkbox
                    checked={selected.has(keyOf(item))}
                    onChange={() => setSelected((prev) => {
                      const next = new Set(prev)
                      const key = keyOf(item)
                      if (next.has(key)) next.delete(key); else next.add(key)
                      return next
                    })}
                  />
                </TableCell>
                <TableCell>{item.theme}</TableCell><TableCell>{item.article_id}</TableCell>
                <TableCell sx={{ maxWidth: 380, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.title}</TableCell>
                <TableCell><Chip size="small" label={LEVEL_LABEL[item.visibility] || item.visibility} /></TableCell>
                <TableCell>
                  <Chip
                    size="small" variant="outlined"
                    color={item.theme_visible === false ? 'warning' : 'default'}
                    label={item.theme_visible === false ? '主题不可见' : (LEVEL_LABEL[item.visibility] || item.visibility)}
                  />
                </TableCell>
                <TableCell>{item.allowed_users.map((id) => userLabel(id, users)).join('、') || '—'}</TableCell>
                <TableCell>{item.visibility_note || '—'}</TableCell>
                <TableCell><Button size="small" onClick={() => openDrawer(item)}>设置</Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <TablePagination
          component="div" count={total} page={page} rowsPerPage={size}
          onPageChange={(_e, next) => setPage(next)}
          onRowsPerPageChange={(e) => { setSize(Number(e.target.value)); setPage(0) }}
          rowsPerPageOptions={[20, 50, 100, 200]} labelRowsPerPage="每页"
        />
      </Paper>

      <Drawer anchor="right" open={Boolean(themeApplyRow)} onClose={() => setThemeApplyRow(null)}>
        {themeApplyRow && (
          <Box sx={{ width: 420, p: 3, display: 'grid', gap: 2 }}>
            <Typography variant="h5">主题统一设置</Typography>
            <Typography variant="body2" color="text.secondary">
              {themeApplyRow.name} · 共 {themeApplyRow.total.toLocaleString()} 条材料
            </Typography>
            <Alert severity="info">
              主题硬闸门仍优先；若主题为不可见，本主题所有材料对非管理员仍不可见。
            </Alert>
            <FormControl size="small" fullWidth>
              <InputLabel>统一可见性</InputLabel>
              <Select value={themeApplyVisibility} label="统一可见性" onChange={(e) => setThemeApplyVisibility(e.target.value)}>
                {(structure?.levels || ['public', 'authenticated', 'restricted', 'hidden']).map((level) => (
                  <MenuItem key={level} value={level}>{LEVEL_LABEL[level] || level}</MenuItem>
                ))}
              </Select>
            </FormControl>
            {themeApplyVisibility === 'restricted' && userSelect(themeApplyUsers, setThemeApplyUsers, '指定用户')}
            <FormControlLabel control={<Checkbox checked={themeApplyOverwrite} onChange={(e) => setThemeApplyOverwrite(e.target.checked)} />} label="覆盖指定用户" />
            <TextField label="原因（可选）" size="small" value={themeApplyNote} onChange={(e) => setThemeApplyNote(e.target.value)} />
            <Button variant="contained" onClick={() => void saveThemeApply()}>应用到全主题</Button>
          </Box>
        )}
      </Drawer>

      <Drawer anchor="right" open={Boolean(drawerItem)} onClose={() => setDrawerItem(null)}>
        {drawerItem && (
          <Box sx={{ width: 420, p: 3, display: 'grid', gap: 2 }}>
            <Typography variant="h5">单份材料设置</Typography>
            <Typography variant="body2" color="text.secondary">{drawerItem.theme} · #{drawerItem.article_id}</Typography>
            <Typography variant="body2">{drawerItem.title}</Typography>
            {drawerItem.theme_visible === false && (
              <Alert severity="warning">
                该主题当前不可见，单条设置不会生效；请先在结构面板恢复主题可见。
              </Alert>
            )}
            <FormControl size="small" fullWidth>
              <InputLabel>可见性</InputLabel>
              <Select value={drawerVisibility} label="可见性" onChange={(e) => setDrawerVisibility(e.target.value)}>
                {(structure?.levels || ['public', 'authenticated', 'restricted', 'hidden']).map((level) => (
                  <MenuItem key={level} value={level}>{LEVEL_LABEL[level] || level}</MenuItem>
                ))}
              </Select>
            </FormControl>
            {drawerVisibility === 'restricted' && userSelect(drawerUsers, setDrawerUsers)}
            <TextField label="原因/备注" multiline minRows={3} size="small" value={drawerNote} onChange={(e) => setDrawerNote(e.target.value)} />
            <Typography variant="caption" color="text.secondary">
              最近更新：{drawerItem.updated_at || '—'} · {drawerItem.updated_by || '—'}
            </Typography>
            <Button variant="contained" onClick={() => void saveSingle()}>保存单份设置</Button>
          </Box>
        )}
      </Drawer>

      {selected.size > 0 && (
        <Paper
          sx={{
            position: 'fixed', left: '50%', bottom: 24, transform: 'translateX(-50%)',
            zIndex: 1260, p: 1.5, display: 'flex', gap: 1.5, alignItems: 'center',
            flexWrap: 'wrap', maxWidth: 'calc(100vw - 48px)', boxShadow: 10,
          }}
        >
          <Typography variant="subtitle2">已选 {selected.size} 条</Typography>
          {hasHiddenTheme && (
            <Alert severity="warning" sx={{ flexBasis: '100%' }}>
              所选材料包含不可见主题；请先恢复主题可见，再设置单条材料。
            </Alert>
          )}
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>批量可见性</InputLabel>
            <Select value={batchVisibility} label="批量可见性" onChange={(e) => setBatchVisibility(e.target.value)}>
              <MenuItem value="">不改变</MenuItem>
              {(structure?.levels || []).map((level) => (
                <MenuItem key={level} value={level}>{LEVEL_LABEL[level] || level}</MenuItem>
              ))}
            </Select>
          </FormControl>
          {userSelect(batchUsers, setBatchUsers, '追加指定用户')}
          <FormControlLabel control={<Checkbox checked={overwriteUsers} onChange={(e) => setOverwriteUsers(e.target.checked)} />} label="覆盖指定用户" />
          <TextField label="原因（可选）" size="small" value={batchNote} onChange={(e) => setBatchNote(e.target.value)} sx={{ minWidth: 180 }} />
          <Button variant="contained" disabled={busy || hasHiddenTheme} onClick={() => void applyBatch()}>应用到所选</Button>
          <Button size="small" onClick={() => setSelected(new Set())}>清除</Button>
        </Paper>
      )}
    </Box>
  )
}
