import { useCallback, useEffect, useMemo, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, FormControl, MenuItem, Paper, Select,
  Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { RefreshOutlined, DeleteSweepOutlined } from '@mui/icons-material'
import type { EChartsOption } from 'echarts'
import api from '../api/client'
import EChart from '../components/EChart'
import GuideNote from '../components/GuideNote'
import { useAppTheme } from '../context/ThemeContext'
import AdminSubNav from '../components/AdminSubNav'

interface TrendPoint { date: string; count: number; anonymous: number; logged_in: number }
interface ModuleCount { module_key: string; label: string; count: number }
interface StatusCount { status_code: number; count: number }
interface TargetCount { target: string; module_key: string; count: number }
interface HourCount { hour: number; count: number }
interface UserCount { name: string; count: number }
interface Stats {
  days: number; since: string; total: number; anonymous: number; logged_in: number
  trend: TrendPoint[]; by_module: ModuleCount[]; by_status: StatusCount[]
  top_targets: TargetCount[]; hourly: HourCount[]; top_users: UserCount[]
}
interface AccessLog {
  log_id: string; username: string; module_key: string; path: string
  method: string; status_code: number; ip: string; user_agent: string
  target: string; is_anonymous: number; created_at: string
}
interface LogsPayload { items: AccessLog[]; total: number; page: number; size: number; pages: number }

const EMPTY_STATS: Stats = {
  days: 14, since: '', total: 0, anonymous: 0, logged_in: 0,
  trend: [], by_module: [], by_status: [], top_targets: [], hourly: [], top_users: [],
}

function StatCard({ label, value, hint }: { label: string; value: string | number; hint: string }): ReactElement {
  return (
    <Paper sx={{ p: 2, flex: 1, minWidth: 150 }}>
      <Typography variant="caption" color="text.secondary">{label}</Typography>
      <Typography variant="h1" sx={{ my: 0.6 }}>{value}</Typography>
      <Typography variant="caption" color="text.secondary">{hint}</Typography>
    </Paper>
  )
}

export default function AccessLogsPage(): ReactElement {
  const { tokens } = useAppTheme()
  const [days, setDays] = useState(14)
  const [stats, setStats] = useState<Stats>(EMPTY_STATS)
  const [logs, setLogs] = useState<LogsPayload>({ items: [], total: 0, page: 1, size: 20, pages: 0 })
  const [moduleFilter, setModuleFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [keyword, setKeyword] = useState('')
  const [page, setPage] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const loadStats = useCallback(async () => {
    const response = await api.get('/api/v1/admin/access-stats', { params: { days } })
    setStats(response.data.data as Stats)
  }, [days])

  const loadLogs = useCallback(async () => {
    const response = await api.get('/api/v1/admin/access-logs', {
      params: { page, size: 20, module: moduleFilter, status: statusFilter, keyword },
    })
    setLogs(response.data.data as LogsPayload)
  }, [page, moduleFilter, statusFilter, keyword])

  const refresh = useCallback(async () => {
    setBusy(true)
    setError('')
    try {
      await Promise.all([loadStats(), loadLogs()])
    } catch {
      setError('日志数据加载失败（需要 admin 权限）')
    } finally {
      setBusy(false)
    }
  }, [loadStats, loadLogs])

  useEffect(() => { void refresh() }, [refresh])

  const prune = async () => {
    setBusy(true)
    try {
      const response = await api.post('/api/v1/admin/access-logs/prune', null, { params: { keep_days: 30 } })
      setNotice(`已清理 ${response.data.data.removed} 条 30 天前的访问日志`)
      await refresh()
    } catch {
      setError('清理失败')
    } finally {
      setBusy(false)
    }
  }

  const axisColor = tokens.textSecondary
  const splitColor = tokens.divider
  const palette = [tokens.primary, tokens.secondary, '#d98b5f', '#7f9cc0', '#b48bc4', '#8fa85c']

  const baseText = { color: axisColor, fontSize: 11 }
  const trendOption = useMemo<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', backgroundColor: tokens.panelBg, borderColor: tokens.panelBorder, textStyle: { color: tokens.textPrimary } },
    legend: { data: ['登录访问', '匿名访问'], textStyle: baseText, top: 0 },
    grid: { left: 44, right: 16, top: 34, bottom: 28 },
    xAxis: { type: 'category', data: stats.trend.map((d) => d.date.slice(5)), axisLabel: baseText, axisLine: { lineStyle: { color: splitColor } } },
    yAxis: { type: 'value', axisLabel: baseText, splitLine: { lineStyle: { color: splitColor } } },
    series: [
      { name: '登录访问', type: 'bar', stack: 'total', data: stats.trend.map((d) => d.logged_in), itemStyle: { color: palette[0] } },
      { name: '匿名访问', type: 'bar', stack: 'total', data: stats.trend.map((d) => d.anonymous), itemStyle: { color: palette[1] } },
    ],
  } as EChartsOption), [stats.trend, tokens])

  const moduleOption = useMemo<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item', backgroundColor: tokens.panelBg, borderColor: tokens.panelBorder, textStyle: { color: tokens.textPrimary } },
    legend: { type: 'scroll', bottom: 0, textStyle: baseText },
    series: [{
      type: 'pie', radius: ['42%', '68%'], center: ['50%', '44%'],
      label: { color: tokens.textPrimary, fontSize: 11 },
      data: stats.by_module.map((item, index) => ({
        name: item.label || item.module_key, value: item.count,
        itemStyle: { color: palette[index % palette.length] },
      })),
    }],
  } as EChartsOption), [stats.by_module, tokens])

  const hourOption = useMemo<EChartsOption>(() => ({
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', backgroundColor: tokens.panelBg, borderColor: tokens.panelBorder, textStyle: { color: tokens.textPrimary } },
    grid: { left: 40, right: 16, top: 18, bottom: 28 },
    xAxis: { type: 'category', data: stats.hourly.map((h) => `${h.hour}时`), axisLabel: { ...baseText, interval: 2 }, axisLine: { lineStyle: { color: splitColor } } },
    yAxis: { type: 'value', axisLabel: baseText, splitLine: { lineStyle: { color: splitColor } } },
    series: [{ type: 'bar', data: stats.hourly.map((h) => h.count), itemStyle: { color: palette[1], borderRadius: [3, 3, 0, 0] } }],
  } as EChartsOption), [stats.hourly, tokens])

  const todayCount = stats.trend.length ? stats.trend[stats.trend.length - 1].count : 0

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2, flexWrap: 'wrap' }}>
        <Typography variant="h1">访问日志</Typography>
        <Typography variant="body2" color="text.secondary">资料访问轨迹记录与可视化统计</Typography>
      </Box>
      <AdminSubNav />
      <GuideNote items={[
        '记录受控资源的访问轨迹，字段包括模块、状态码、目标、IP 与匿名标记；用于审计与异常排查，日志本身只读。',
        '筛选条件包括模块、状态码、关键词与是否匿名；统计按近 N 日分组展示，可据此发现异常访问高峰。',
        '清理历史日志调用 POST /api/v1/admin/access-logs/prune?keep_days=30，默认保留 30 天；清理不可撤销，建议先看统计结果。',
        '附件默认需登录或 300 秒 HMAC 签名 URL 才能访问；下载 Top IP 用于识别异常抓取，详见「安全与反爬」。',
      ]} />

      {error && <Alert severity="error">{error}</Alert>}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <Paper sx={{ p: 2, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
        <FormControl size="small" sx={{ minWidth: 130 }}>
          <Select value={days} onChange={(e) => { setDays(Number(e.target.value)); setPage(1) }}>
            <MenuItem value={7}>最近 7 天</MenuItem>
            <MenuItem value={14}>最近 14 天</MenuItem>
            <MenuItem value={30}>最近 30 天</MenuItem>
            <MenuItem value={60}>最近 60 天</MenuItem>
          </Select>
        </FormControl>
        <Button variant="contained" startIcon={<RefreshOutlined />} disabled={busy} onClick={() => void refresh()}>刷新</Button>
        <Button variant="outlined" color="warning" startIcon={<DeleteSweepOutlined />} disabled={busy} onClick={() => void prune()}>清理 30 天前日志</Button>
        <Chip size="small" variant="outlined" label={`统计起点 ${stats.since || '—'}`} />
      </Paper>

      <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
        <StatCard label="总访问次数" value={stats.total} hint={`最近 ${stats.days} 天`} />
        <StatCard label="今日访问" value={todayCount} hint="按本机日期统计" />
        <StatCard label="登录访问" value={stats.logged_in} hint="已认证用户" />
        <StatCard label="匿名访问" value={stats.anonymous} hint="免登录公开模块" />
      </Box>

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1.6fr 1fr' }, gap: 2 }}>
        <Paper sx={{ p: 2 }}>
          <Typography variant="h5" gutterBottom>访问趋势</Typography>
          <EChart option={trendOption} height={260} />
        </Paper>
        <Paper sx={{ p: 2 }}>
          <Typography variant="h5" gutterBottom>模块访问分布</Typography>
          <EChart option={moduleOption} height={260} />
        </Paper>
      </Box>

      <Paper sx={{ p: 2 }}>
        <Typography variant="h5" gutterBottom>时段分布（24 小时）</Typography>
        <EChart option={hourOption} height={200} />
      </Paper>

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, gap: 2 }}>
        <Paper sx={{ p: 2 }}>
          <Typography variant="h5" gutterBottom>热门资料 Top 10</Typography>
          {stats.top_targets.length === 0 ? (
            <Typography variant="body2" color="text.secondary">暂无目标级访问记录</Typography>
          ) : (
            <Table size="small">
              <TableHead><TableRow><TableCell>目标</TableCell><TableCell>模块</TableCell><TableCell align="right">次数</TableCell></TableRow></TableHead>
              <TableBody>
                {stats.top_targets.map((row, i) => (
                  <TableRow key={`${row.target}-${i}`}>
                    <TableCell sx={{ maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{row.target}</TableCell>
                    <TableCell><Chip size="small" label={row.module_key} variant="outlined" /></TableCell>
                    <TableCell align="right">{row.count}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Paper>
        <Paper sx={{ p: 2 }}>
          <Typography variant="h5" gutterBottom>访问来源</Typography>
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 2 }}>
            {stats.by_status.map((row) => (
              <Chip key={row.status_code} size="small" label={`HTTP ${row.status_code} · ${row.count}`}
                color={row.status_code >= 400 ? 'warning' : 'success'} variant="outlined" />
            ))}
          </Box>
          <Table size="small">
            <TableHead><TableRow><TableCell>用户</TableCell><TableCell align="right">次数</TableCell></TableRow></TableHead>
            <TableBody>
              {stats.top_users.map((row) => (
                <TableRow key={row.name}><TableCell>{row.name || '—'}</TableCell><TableCell align="right">{row.count}</TableCell></TableRow>
              ))}
            </TableBody>
          </Table>
        </Paper>
      </Box>

      <Paper sx={{ p: 2 }}>
        <Typography variant="h5" gutterBottom>访问明细</Typography>
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mb: 2, alignItems: 'center' }}>
          <TextField size="small" label="路径 / 目标 / 用户" value={keyword}
            onChange={(e) => { setKeyword(e.target.value); setPage(1) }} sx={{ minWidth: 220 }} />
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <Select value={moduleFilter} displayEmpty onChange={(e) => { setModuleFilter(e.target.value); setPage(1) }}>
              <MenuItem value="">全部模块</MenuItem>
              {stats.by_module.map((m) => <MenuItem key={m.module_key} value={m.module_key}>{m.label || m.module_key}</MenuItem>)}
            </Select>
          </FormControl>
          <FormControl size="small" sx={{ minWidth: 130 }}>
            <Select value={statusFilter} displayEmpty onChange={(e) => { setStatusFilter(e.target.value); setPage(1) }}>
              <MenuItem value="">全部状态</MenuItem>
              {[200, 400, 401, 403, 404, 500].map((s) => <MenuItem key={s} value={String(s)}>{s}</MenuItem>)}
            </Select>
          </FormControl>
          <Chip size="small" label={`共 ${logs.total} 条`} />
          <Box sx={{ flexGrow: 1 }} />
          <Button size="small" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>上一页</Button>
          <Typography variant="caption">{logs.page} / {Math.max(1, logs.pages)}</Typography>
          <Button size="small" disabled={page >= logs.pages} onClick={() => setPage((p) => p + 1)}>下一页</Button>
        </Box>
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>时间</TableCell><TableCell>用户</TableCell><TableCell>模块</TableCell>
                <TableCell>路径 / 目标</TableCell><TableCell>状态</TableCell><TableCell>来源 IP</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {logs.items.map((row) => (
                <TableRow key={row.log_id} hover>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{row.created_at.replace('T', ' ')}</TableCell>
                  <TableCell>{row.is_anonymous ? <Chip size="small" label="匿名" /> : row.username || '—'}</TableCell>
                  <TableCell><Chip size="small" variant="outlined" label={row.module_key} /></TableCell>
                  <TableCell sx={{ maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {row.path}{row.target ? ` · ${row.target}` : ''}
                  </TableCell>
                  <TableCell>
                    <Chip size="small" label={row.status_code} color={row.status_code >= 400 ? 'warning' : 'success'} variant="outlined" />
                  </TableCell>
                  <TableCell>{row.ip || '—'}</TableCell>
                </TableRow>
              ))}
              {!logs.items.length && (
                <TableRow><TableCell colSpan={6} align="center">
                  <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>暂无访问记录</Typography>
                </TableCell></TableRow>
              )}
            </TableBody>
          </Table>
        </Box>
      </Paper>
    </Box>
  )
}
