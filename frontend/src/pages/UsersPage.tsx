import { useCallback, useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent,
  DialogTitle, FormControlLabel, MenuItem, Paper, Select, Switch, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import AddOutlined from '@mui/icons-material/AddOutlined'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'
import GuideNote from '../components/GuideNote'
import AdminSubNav from '../components/AdminSubNav'

interface UserItem {
  user_id: string
  username: string
  display_name: string
  role: string
  disabled: boolean
  token_version: number
  feedback_submit_only: boolean
  created_at: string | null
  updated_at: string | null
  updated_by: string | null
}

const ROLE_LABEL: Record<string, string> = {
  viewer: '只读', editor: '复核编辑', admin: '管理员',
}

const NOTES = [
  '仅管理员可创建与管理账号；角色为 viewer（只读）、editor（复核编辑）、admin（管理员）三级。',
  '「会话代次」随每次重置密码或强制下线 +1。代次变化即表示该用户此前所有会话已失效，需用新密码重新登录；列表在操作完成后自动刷新并体现。',
  '「提交专用」账号可提交反馈，但不能在前端或接口查看个人已提交记录，适用于公众共享账号。',
  '停用账号后该用户无法登录；不能对当前登录的自身账号重置密码或强制下线，也不能降级或停用自身，避免管理员自锁。',
  '至少保留一名启用的管理员；所有变更均写入审计日志，密码不会记录在案。',
]

export default function UsersPage(): ReactElement {
  const [items, setItems] = useState<UserItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [currentUserId, setCurrentUserId] = useState('')
  const [adminCount, setAdminCount] = useState(0)

  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState({ username: '', display_name: '', password: '', role: 'viewer', feedback_submit_only: false })
  const [editUser, setEditUser] = useState<UserItem | null>(null)
  const [editForm, setEditForm] = useState({ display_name: '', role: 'viewer', disabled: false, feedback_submit_only: false })
  const [resetUser, setResetUser] = useState<UserItem | null>(null)
  const [resetPassword, setResetPassword] = useState('')
  const [revokeUser, setRevokeUser] = useState<UserItem | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [users, me] = await Promise.all([
        api.get('/api/v1/admin/users'),
        api.get('/api/v1/auth/me'),
      ])
      const list: UserItem[] = users.data.data.items
      setItems(list)
      setCurrentUserId(me.data.data?.user_id || '')
      setAdminCount(list.filter((item) => item.role === 'admin' && !item.disabled).length)
    } catch (err: unknown) {
      setError(describeApiError(err, '用户列表加载失败（需要 admin 权限）'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void load() }, [load])

  const isSelf = (item: UserItem) => Boolean(currentUserId) && item.user_id === currentUserId
  const isLastAdmin = (item: UserItem) =>
    item.role === 'admin' && !item.disabled && adminCount <= 1

  const create = async () => {
    setError('')
    try {
      await api.post('/api/v1/admin/users', form)
      setCreateOpen(false)
      setForm({ username: '', display_name: '', password: '', role: 'viewer', feedback_submit_only: false })
      setMessage('用户创建成功')
      await load()
    } catch (err: unknown) {
      setError(describeApiError(err, '创建失败'))
    }
  }

  const openEdit = (item: UserItem) => {
    setEditUser(item)
    setEditForm({
      display_name: item.display_name || '',
      role: item.role,
      disabled: item.disabled,
      feedback_submit_only: item.feedback_submit_only,
    })
  }

  const saveEdit = async () => {
    if (!editUser) return
    setError('')
    try {
      await api.patch(`/api/v1/admin/users/${editUser.user_id}`, editForm)
      setEditUser(null)
      setMessage('用户信息已更新')
      await load()
    } catch (err: unknown) {
      setError(describeApiError(err, '保存失败'))
    }
  }

  const reset = async () => {
    if (!resetUser) return
    setError('')
    try {
      await api.post(`/api/v1/admin/users/${resetUser.user_id}/reset-password`, {
        password: resetPassword,
      })
      setMessage(`密码已重置，${resetUser.username} 的全部会话已失效`)
      setResetUser(null)
      setResetPassword('')
      await load()
    } catch (err: unknown) {
      setError(describeApiError(err, '重置密码失败'))
    }
  }

  const revoke = async () => {
    if (!revokeUser) return
    setError('')
    try {
      const response = await api.post(`/api/v1/admin/users/${revokeUser.user_id}/revoke`)
      const version = response.data?.data?.token_version
      setMessage(
        `已强制下线：${revokeUser.username}` +
        (typeof version === 'number' ? `（会话代次 v${version}）` : '')
      )
      setRevokeUser(null)
      await load()
    } catch (err: unknown) {
      setError(describeApiError(err, '强制下线失败'))
    }
  }

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <AdminSubNav />
      <GuideNote title="使用与逻辑说明" items={NOTES} />
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
        <Typography variant="h6" sx={{ flexGrow: 1 }}>用户管理</Typography>
        <Button
          variant="contained" size="small" startIcon={<AddOutlined />}
          onClick={() => setCreateOpen(true)}
        >
          新建用户
        </Button>
      </Box>

      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}

      <Paper variant="outlined">
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>用户名</TableCell>
              <TableCell>显示名</TableCell>
              <TableCell>角色</TableCell>
              <TableCell>账号状态</TableCell>
              <TableCell>提交专用</TableCell>
              <TableCell>
                <Tooltip title="每次重置密码或强制下线后 +1，旧会话立即失效">
                  <span>会话代次</span>
                </Tooltip>
              </TableCell>
              <TableCell>创建时间</TableCell>
              <TableCell>更新时间</TableCell>
              <TableCell align="right">操作</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {items.map((item) => (
              <TableRow key={item.user_id} hover>
                <TableCell sx={{ fontWeight: 600 }}>
                  {item.username}
                  {isSelf(item) && (
                    <Chip size="small" label="当前账号" color="primary" variant="outlined" sx={{ ml: 0.75 }} />
                  )}
                </TableCell>
                <TableCell>{item.display_name || '—'}</TableCell>
                <TableCell>
                  <Chip
                    size="small" variant="outlined"
                    color={item.role === 'admin' ? 'primary' : item.role === 'editor' ? 'info' : 'default'}
                    label={ROLE_LABEL[item.role] || item.role}
                  />
                </TableCell>
                <TableCell>
                  <Chip size="small" label={item.disabled ? '已停用' : '启用'}
                    color={item.disabled ? 'default' : 'success'} variant="outlined" />
                </TableCell>
                <TableCell>
                  <Chip size="small" variant="outlined" color={item.feedback_submit_only ? 'warning' : 'default'}
                    label={item.feedback_submit_only ? '是' : '否'} />
                </TableCell>
                <TableCell>
                  <Tooltip title="代次 > 0 表示该账号的历史会话已被重置或下线过">
                    <Chip
                      size="small" variant="outlined"
                      color={item.token_version > 0 ? 'warning' : 'default'}
                      label={`v${item.token_version}`}
                    />
                  </Tooltip>
                </TableCell>
                <TableCell>{item.created_at || '—'}</TableCell>
                <TableCell>{item.updated_at || '—'}</TableCell>
                <TableCell align="right">
                  <Box sx={{ display: 'flex', gap: 0.5, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                    <Button size="small" onClick={() => openEdit(item)}>编辑</Button>
                    <Tooltip title={isSelf(item) ? '不能对当前账号重置密码' : ''}>
                      <span>
                        <Button
                          size="small" disabled={isSelf(item)}
                          onClick={() => { setResetUser(item); setResetPassword('') }}
                        >
                          重置密码
                        </Button>
                      </span>
                    </Tooltip>
                    <Tooltip title={isSelf(item) ? '不能强制下线当前账号' : item.disabled ? '账号已停用' : ''}>
                      <span>
                        <Button
                          size="small" disabled={item.disabled || isSelf(item)}
                          onClick={() => setRevokeUser(item)}
                        >
                          强制下线
                        </Button>
                      </span>
                    </Tooltip>
                  </Box>
                </TableCell>
              </TableRow>
            ))}
            {!loading && items.length === 0 && (
              <TableRow><TableCell colSpan={9} align="center">暂无用户</TableCell></TableRow>
            )}
          </TableBody>
        </Table>
      </Paper>

      <Dialog open={createOpen} onClose={() => setCreateOpen(false)} fullWidth maxWidth="sm">
        <DialogTitle>新建用户</DialogTitle>
        <DialogContent sx={{ display: 'grid', gap: 2, mt: 1 }}>
          <TextField label="用户名" value={form.username} size="small"
            onChange={(e) => setForm({ ...form, username: e.target.value })} />
          <TextField label="显示名" value={form.display_name} size="small"
            onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
          <TextField label="初始密码" type="password" value={form.password} size="small"
            helperText="至少 8 位，须包含字母与数字"
            onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <Select size="small" value={form.role}
            onChange={(e) => setForm({ ...form, role: e.target.value })}>
            {Object.entries(ROLE_LABEL).map(([key, label]) => (
              <MenuItem key={key} value={key}>{key} · {label}</MenuItem>
            ))}
          </Select>
          <FormControlLabel
            control={<Switch checked={form.feedback_submit_only}
              onChange={(e) => setForm({ ...form, feedback_submit_only: e.target.checked })} />}
            label="提交专用（不可查看已提交记录）"
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCreateOpen(false)}>取消</Button>
          <Button variant="contained" onClick={() => void create()}>创建</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={Boolean(editUser)} onClose={() => setEditUser(null)} fullWidth maxWidth="sm">
        <DialogTitle>编辑用户：{editUser?.username}</DialogTitle>
        <DialogContent sx={{ display: 'grid', gap: 2, mt: 1 }}>
          <TextField label="显示名" value={editForm.display_name} size="small"
            onChange={(e) => setEditForm({ ...editForm, display_name: e.target.value })} />
          <Select size="small" value={editForm.role}
            onChange={(e) => setEditForm({ ...editForm, role: e.target.value })}>
            {Object.entries(ROLE_LABEL).map(([key, label]) => (
              <MenuItem key={key} value={key}>{key} · {label}</MenuItem>
            ))}
          </Select>
          <FormControlLabel
            control={<Switch checked={editForm.feedback_submit_only}
              onChange={(e) => setEditForm({ ...editForm, feedback_submit_only: e.target.checked })} />}
            label="提交专用（不可查看已提交记录）"
          />
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Switch checked={!editForm.disabled}
              onChange={(e) => setEditForm({ ...editForm, disabled: !e.target.checked })} />
            <Typography variant="body2">账号启用</Typography>
          </Box>
          {editUser && isSelf(editUser) && (
            <Alert severity="warning">当前登录账号不能降级或停用</Alert>
          )}
          {editUser && isLastAdmin(editUser) && (
            <Alert severity="warning">这是唯一启用的管理员，不能降级或停用</Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditUser(null)}>取消</Button>
          <Button variant="contained" onClick={() => void saveEdit()}>保存</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={Boolean(resetUser)} onClose={() => setResetUser(null)} fullWidth maxWidth="sm">
        <DialogTitle>重置密码：{resetUser?.username}</DialogTitle>
        <DialogContent sx={{ mt: 1 }}>
          <TextField fullWidth label="新密码" type="password" size="small"
            value={resetPassword}
            helperText="至少 8 位，须包含字母与数字；重置后该用户全部会话失效，会话代次 +1"
            onChange={(e) => setResetPassword(e.target.value)} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setResetUser(null)}>取消</Button>
          <Button variant="contained" onClick={() => void reset()}>重置</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={Boolean(revokeUser)} onClose={() => setRevokeUser(null)} fullWidth maxWidth="xs">
        <DialogTitle>强制下线</DialogTitle>
        <DialogContent sx={{ mt: 1 }}>
          <Typography variant="body2">
            确认强制下线「{revokeUser?.username}」？该用户全部已登录会话将立即失效，
            会话代次 +1，需重新登录。此操作不会停用账号。
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRevokeUser(null)}>取消</Button>
          <Button variant="contained" color="warning" onClick={() => void revoke()}>确认下线</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
