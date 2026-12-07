import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Checkbox, Chip, FormControlLabel, LinearProgress, MenuItem,
  Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'
import GuideNote from '../components/GuideNote'
import AdapterDrawer from '../components/AdapterDrawer'
import EvidenceTierHelp from '../components/EvidenceTierHelp'
import AdminSubNav from '../components/AdminSubNav'

interface RegisteredTheme {
  theme: string
  name: string
  db_path: string
  adapter: string
  evidence_tier: string
  enabled: number
}

export default function AdminPage(): ReactElement {
  const [themes, setThemes] = useState<RegisteredTheme[]>([])
  const [report, setReport] = useState<Record<string, unknown> | null>(null)
  const [reconcile, setReconcile] = useState<Record<string, unknown> | null>(null)
  const [dryRun, setDryRun] = useState(true)
  const [selected, setSelected] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [job, setJob] = useState<{ run_id: string; status: string } | null>(null)
  const [tierDraft, setTierDraft] = useState<Record<string, string>>({})
  const [tierHelpOpen, setTierHelpOpen] = useState(false)

  // 后端对 HTTPException 返回 { detail }，按状态码给出真实原因，避免一律误报权限
  const describeError = (err: unknown, fallback: string): string => {
    const e = err as {
      response?: { status?: number; data?: { detail?: string; message?: string } }
      code?: string
      message?: string
    }
    const status = e?.response?.status
    const detail = describeApiError(err, '')
    if (status === 401) return '会话已失效，请重新登录后再试'
    if (status === 403) return '当前账号无 admin 权限，请联系管理员'
    if (status === 409) return '已有同步或对账任务正在运行，请等待其结束后再试'
    if (status === 429) return '请求过于频繁，请稍后再试'
    if (e?.code === 'ECONNABORTED' || e?.code === 'ETIMEDOUT') return '请求超时，请检查服务是否运行'
    if (!status) return `网络错误：${e?.message || '无法连接服务'}`
    return detail ? `${fallback}：${detail}` : `${fallback}（HTTP ${status}）`
  }

  // 后台任务轮询：单次请求只提交任务，状态由 jobs 端点查询，避免 30 秒超时
  const pollJob = async (pollUrl: string): Promise<Record<string, unknown>> => {
    for (let i = 0; i < 240; i += 1) {
      const response = await api.get(pollUrl)
      const data = response.data.data as Record<string, unknown>
      setJob({ run_id: String(data.run_id || ''), status: String(data.status || '') })
      const status = String(data.status || '')
      if (['done', 'failed', 'cancelled', 'interrupted'].includes(status)) return data
      await new Promise((resolve) => setTimeout(resolve, 1500))
    }
    throw new Error('轮询超时（超过 6 分钟仍未结束）')
  }

  const load = async () => {
    const [registry, syncReport] = await Promise.all([
      api.get('/api/v1/themes/registry'),
      api.get('/api/v1/sync/report'),
    ])
    setThemes(registry.data.data.items)
    setReport(syncReport.data.data)
  }

  useEffect(() => { void load().catch(() => setError('管理数据加载失败')) }, [])

  const runSync = async () => {
    setBusy(true)
    setError('')
    setMessage('')
    setJob(null)
    try {
      const response = await api.post('/api/v1/sync/run', {
        dry_run: dryRun,
        themes: selected ? [selected] : [],
        background: true,
      })
      const submitted = response.data.data as { run_id: string; poll: string }
      setJob({ run_id: submitted.run_id, status: 'submitted' })
      const finished = await pollJob(submitted.poll)
      if (finished.status === 'done') {
        const resultTotals = ((finished.result as Record<string, unknown> | null)?.totals || {}) as Record<string, number>
        setMessage(
          `${dryRun ? '试运行' : '同步'}完成：新增 ${resultTotals.added ?? 0} · 变更 ${resultTotals.changed ?? 0} · ` +
          `失效 ${resultTotals.orphaned ?? 0} · 无变化 ${resultTotals.unchanged ?? 0}`,
        )
        await load()
      } else {
        setError(`同步${finished.status === 'failed' ? '失败' : '未正常结束'}：${String(finished.error || '无错误信息')}`)
      }
    } catch (err: unknown) {
      setError(describeError(err, '同步执行失败'))
    } finally {
      setBusy(false)
    }
  }

  const runReconcile = async () => {
    setBusy(true)
    setError('')
    setMessage('')
    setJob(null)
    try {
      const response = await api.post('/api/v1/sync/reconcile', null, { params: { background: true } })
      const submitted = response.data.data as { run_id: string; poll: string }
      setJob({ run_id: submitted.run_id, status: 'submitted' })
      const finished = await pollJob(submitted.poll)
      if (finished.status === 'done') {
        setReconcile(finished.result as Record<string, unknown>)
        setMessage('对账完成')
      } else {
        setError(`对账${finished.status === 'failed' ? '失败' : '未正常结束'}：${String(finished.error || '无错误信息')}`)
      }
    } catch (err: unknown) {
      setError(describeError(err, '对账失败'))
    } finally {
      setBusy(false)
    }
  }

  const toggleTheme = async (theme: RegisteredTheme) => {
    setBusy(true)
    setError('')
    try {
      // 注册接口是 UPSERT：必须回填原字段，否则 name/adapter/evidence_tier 会被默认值覆盖
      await api.post('/api/v1/themes/register', {
        theme: theme.theme,
        name: theme.name,
        adapter: theme.adapter,
        evidence_tier: theme.evidence_tier,
        enabled: !theme.enabled,
      })
      await load()
    } catch (err: unknown) {
      setError(describeError(err, '启用/停用失败'))
    } finally {
      setBusy(false)
    }
  }

  const saveTier = async (theme: RegisteredTheme) => {
    const evidenceTier = tierDraft[theme.theme] ?? theme.evidence_tier
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const response = await api.post('/api/v1/themes/evidence-tier', {
        theme: theme.theme,
        evidence_tier: evidenceTier,
      })
      setMessage(
        `${theme.theme} 证据级已设为 ${String(response.data.data.evidence_tier)}；` +
        '该主题已有来源记录已同步更新。',
      )
      await load()
      setTierDraft((prev) => {
        const next = { ...prev }
        delete next[theme.theme]
        return next
      })
    } catch (err: unknown) {
      setError(describeError(err, '证据级保存失败'))
    } finally {
      setBusy(false)
    }
  }

  const totals = (report?.totals as Record<string, number> | undefined) || {}

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">同步与对账</Typography>
        <Typography variant="body2" color="text.secondary">主题注册、增量同步与一致性对账</Typography>
      </Box>
      <AdminSubNav />
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}
      <GuideNote items={[
        '主题注册：扫描归档根目录下含 db/*.sqlite3 与 manifest.json 的目录；新主题自动登记但默认禁用，需点击「启用」后才会参与同步。',
        '启用/停用会调用注册接口的 UPSERT 逻辑，前端自动回填名称、适配器与证据级，避免其他字段被默认值覆盖；操作需要 admin 权限。',
        '证据级（S/A/B/C）可在表格中直接修改并保存：使用专用端点只改该字段，并把新级别写入该主题全部已有来源记录；后续同步抽取时也会下推到新来源，事件详情可逐条查看。',
        '稳定键为 source_url（数据库自增 id 在整库重建时会变化）；变更由标题、发布者、发布时间与正文哈希的组合指纹判定，分为新增 / 变更 / 失效 / 无变化四类。',
        '首次同步务必勾选「仅试运行（dry-run）」预览；同步与对账均以后台任务提交，页面轮询状态，同一时刻只允许一个任务，期间按钮禁用。',
        '执行结果按真实原因提示：会话失效需重新登录、无 admin 权限请联系管理员、已有任务运行需等待、请求过频请稍后再试；不再笼统显示为权限错误。',
        '全量对账比较期望与实际事件数，差异率超过阈值会告警；报告另存于 data/exports/sync_report.json。',
      ]} />
      <EvidenceTierHelp
        expanded={tierHelpOpen}
        onChange={() => setTierHelpOpen((prev) => !prev)}
      />
      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
          <FormControlLabel control={<Checkbox checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />} label="仅试运行（dry-run）" />
          <Button variant="contained" disabled={busy} onClick={() => void runSync()}>执行同步</Button>
          <Button variant="outlined" disabled={busy} onClick={() => void runReconcile()}>全量对账</Button>
          <Chip size="small" variant="outlined" label={`已注册 ${themes.length} 个主题`} />
          {job && <Chip size="small" label={`任务 ${job.run_id.slice(0, 8)} · ${job.status}`} />}
        </Box>
        {busy && <LinearProgress sx={{ mt: 1.2 }} />}
      </Paper>
      <Paper>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>主题</TableCell><TableCell>名称</TableCell><TableCell>适配器</TableCell>
              <TableCell>
                证据级
                <Button
                  size="small"
                  sx={{ ml: 0.8, minWidth: 0, p: 0, fontSize: 12 }}
                  onClick={() => setTierHelpOpen(true)}
                >
                  级别说明
                </Button>
              </TableCell>
              <TableCell>状态</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {themes.map((theme) => (
              <TableRow key={theme.theme} hover sx={{ cursor: 'pointer' }} onClick={() => setSelected(theme.theme === selected ? '' : theme.theme)}>
                <TableCell>{theme.theme}</TableCell>
                <TableCell>{theme.name}</TableCell>
                <TableCell>{theme.adapter}</TableCell>
                <TableCell>
                  <Box
                    sx={{ display: 'flex', alignItems: 'center', gap: 0.6 }}
                    onClick={(event) => event.stopPropagation()}
                  >
                    <TextField
                      select
                      size="small"
                      value={tierDraft[theme.theme] ?? theme.evidence_tier}
                      onChange={(event) => setTierDraft((prev) => ({
                        ...prev, [theme.theme]: event.target.value,
                      }))}
                      sx={{ width: 76 }}
                    >
                      {['S', 'A', 'B', 'C'].map((tier) => (
                        <MenuItem key={tier} value={tier}>{tier}</MenuItem>
                      ))}
                    </TextField>
                    <Button
                      size="small"
                      disabled={busy || (tierDraft[theme.theme] ?? theme.evidence_tier) === theme.evidence_tier}
                      onClick={() => void saveTier(theme)}
                    >
                      保存
                    </Button>
                  </Box>
                </TableCell>
                <TableCell>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.8 }}>
                    <Chip size="small" color={theme.enabled ? 'success' : 'default'} label={theme.enabled ? '已启用' : '未启用'} />
                    <Button
                      size="small"
                      disabled={busy}
                      onClick={(event) => { event.stopPropagation(); void toggleTheme(theme) }}
                    >
                      {theme.enabled ? '停用' : '启用'}
                    </Button>
                  </Box>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>
      {report && (
        <Paper sx={{ p: 2 }}>
          <Typography variant="h5" gutterBottom>最近同步报告</Typography>
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            <Chip label={`新增 ${totals.added ?? 0}`} />
            <Chip label={`变更 ${totals.changed ?? 0}`} />
            <Chip label={`失效 ${totals.orphaned ?? 0}`} />
            <Chip label={`无变化 ${totals.unchanged ?? 0}`} />
            <Chip label={`新增复核 ${totals.review_added ?? 0}`} />
            <Chip variant="outlined" label={`批次 ${String(report.run_id || '').slice(0, 12)}`} />
          </Box>
        </Paper>
      )}
      {reconcile && (
        <Paper sx={{ p: 2 }}>
          <Typography variant="h5" gutterBottom>对账结果</Typography>
          <Typography variant="body2">
            期望 {String(reconcile.expected_events)} · 实际 {String(reconcile.actual_events)} · 差异率 {String(reconcile.difference_rate)} · 阈值 {String(reconcile.threshold)}
          </Typography>
          {Boolean(reconcile.alert) && <Alert severity="warning" sx={{ mt: 1 }}>事件数差异超过阈值，请检查抽取规则或增量日志</Alert>}
        </Paper>
      )}
      <AdapterDrawer />
    </Box>
  )
}
