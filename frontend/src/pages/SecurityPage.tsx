import { useEffect, useState, type ReactElement } from 'react'
import { Alert, Box, Button, Chip, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import AdminSubNav from '../components/AdminSubNav'

interface Blocked { ip: string; remaining_seconds: number }
interface DownloadStat { ip: string; last_hour: number }
interface SettingItem {
  key: string
  value: string
  kind: 'str' | 'int' | 'cidr'
  group: string
  label: string
  description: string
  minimum: number
  maximum: number
}

export default function SecurityPage(): ReactElement {
  const [blocked, setBlocked] = useState<Blocked[]>([])
  const [downloads, setDownloads] = useState<DownloadStat[]>([])
  const [settings, setSettings] = useState<SettingItem[]>([])
  const [readonly, setReadonly] = useState<Record<string, unknown>>({})
  const [fallback, setFallback] = useState(false)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  const load = async () => {
    const response = await api.get('/api/v1/admin/security')
    const data = response.data.data
    setBlocked(data.blocked)
    setDownloads(data.top_downloads)
    setSettings(data.settings || [])
    setReadonly(data.readonly || {})
    setFallback(Boolean(data.config?.file_public_fallback))
    setDraft(Object.fromEntries((data.settings || []).map((item: SettingItem) => [item.key, item.value])))
  }

  useEffect(() => { void load().catch(() => setError('安全状态加载失败')) }, [])

  const save = async () => {
    setSaving(true)
    setError('')
    setMessage('')
    try {
      await api.post('/api/v1/admin/security/settings', { items: draft })
      setMessage('安全配置已保存，下一个请求即生效')
      await load()
    } catch (err: any) {
      setError(err?.response?.data?.detail || '保存失败，请检查输入格式')
    } finally {
      setSaving(false)
    }
  }

  const reset = async () => {
    setSaving(true)
    setError('')
    setMessage('')
    try {
      await api.post('/api/v1/admin/security/settings/reset')
      setMessage('已恢复出厂配置')
      await load()
    } catch {
      setError('恢复默认失败')
    } finally {
      setSaving(false)
    }
  }

  const unblock = async (ip: string) => {
    try {
      await api.post('/api/v1/admin/security/unblock', { ip })
      setMessage(`已解除封禁：${ip}`)
      await load()
    } catch {
      setError('解除封禁失败')
    }
  }

  const groups = [...new Set(settings.map((item) => item.group))]

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">安全与反爬</Typography>
        <Typography variant="body2" color="text.secondary">网络边界、下载熔断、接口限流与附件签名状态</Typography>
      </Box>
      <AdminSubNav />
      <GuideNote items={[
        '服务默认只监听 127.0.0.1；监听地址与端口属于启动期配置，需修改 .env 并重启服务，页面只做展示。',
        '下表参数保存后立即生效，无需重启；IP 白名单与可信代理支持逗号分隔的 IP 或 CIDR，留空表示不限制。',
        'FILE_PUBLIC_FALLBACK 是应急开关，仅能在 .env 修改；开启后任何人都能直接读取附件，请谨慎使用。',
        '原始归档库始终只读；数据导出需 confirm=true 二次确认。',
      ]} />
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}

      <Paper sx={{ p: 2, display: 'flex', gap: 1, flexWrap: 'wrap' }}>
        <Chip label={`监听地址 ${String(readonly.app_host || '—')}:${String(readonly.app_port || '—')}（需重启）`} variant="outlined" />
        <Chip color={fallback ? 'warning' : 'success'}
              label={`匿名附件 ${fallback ? '已开放（应急）' : '已禁止'}（仅 .env）`} />
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="h5">运行时可配置参数</Typography>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Button variant="contained" size="small" onClick={() => void save()} disabled={saving || !settings.length}>保存并生效</Button>
            <Button size="small" onClick={() => void reset()} disabled={saving}>恢复默认</Button>
          </Box>
        </Box>
        {groups.map((group) => (
          <Box key={group} sx={{ mb: 2 }}>
            <Typography variant="subtitle2" color="primary" sx={{ mb: 0.5 }}>{group}</Typography>
            <Table size="small">
              <TableHead><TableRow><TableCell>参数</TableCell><TableCell>取值</TableCell><TableCell>说明</TableCell></TableRow></TableHead>
              <TableBody>
                {settings.filter((item) => item.group === group).map((item) => (
                  <TableRow key={item.key}>
                    <TableCell sx={{ width: 220 }}>{item.label}<Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>{item.key}</Typography></TableCell>
                    <TableCell sx={{ width: 220 }}>
                      <TextField
                        size="small"
                        fullWidth
                        value={draft[item.key] ?? ''}
                        onChange={(e) => setDraft((prev) => ({ ...prev, [item.key]: e.target.value }))}
                        inputProps={item.kind === 'int' ? { inputMode: 'numeric', min: item.minimum, max: item.maximum } : {}}
                        error={item.kind === 'int' && (draft[item.key] ?? '').trim() !== '' && Number.isNaN(Number(draft[item.key]))}
                        helperText={item.kind === 'int' ? `${item.minimum}—${item.maximum}` : undefined}
                      />
                    </TableCell>
                    <TableCell><Typography variant="caption" color="text.secondary">{item.description}</Typography></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        ))}
      </Paper>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2 }}><Typography variant="h5">当前封禁 IP</Typography></Box>
        <Table size="small">
          <TableHead><TableRow><TableCell>IP</TableCell><TableCell>剩余（秒）</TableCell><TableCell>操作</TableCell></TableRow></TableHead>
          <TableBody>
            {blocked.map((item) => (
              <TableRow key={item.ip}>
                <TableCell>{item.ip}</TableCell>
                <TableCell>{item.remaining_seconds}</TableCell>
                <TableCell><Button size="small" onClick={() => void unblock(item.ip)}>解除</Button></TableCell>
              </TableRow>
            ))}
            {!blocked.length && <TableRow><TableCell colSpan={3}><Typography variant="body2" color="text.secondary" sx={{ p: 1 }}>暂无封禁</Typography></TableCell></TableRow>}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2 }}><Typography variant="h5">附件下载量 Top IP（近 1 小时）</Typography></Box>
        <Table size="small">
          <TableHead><TableRow><TableCell>IP</TableCell><TableCell>下载次数</TableCell></TableRow></TableHead>
          <TableBody>
            {downloads.map((item) => (
              <TableRow key={item.ip}><TableCell>{item.ip}</TableCell><TableCell>{item.last_hour}</TableCell></TableRow>
            ))}
            {!downloads.length && <TableRow><TableCell colSpan={2}><Typography variant="body2" color="text.secondary" sx={{ p: 1 }}>暂无记录</Typography></TableCell></TableRow>}
          </TableBody>
        </Table>
      </Paper>
    </Box>
  )
}
