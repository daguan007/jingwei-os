import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Autocomplete, Box, Button, Checkbox, Chip, Dialog, DialogActions,
  DialogContent, DialogTitle, FormControlLabel, LinearProgress, MenuItem, Paper,
  Select, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'
import GuideNote from '../components/GuideNote'
import { useJobMonitor } from '../context/JobMonitorContext'
import AdminSubNav from '../components/AdminSubNav'

interface LLMConfig {
  provider: string
  ollama_url: string
  ollama_model: string
  deepseek_api_key: string
  deepseek_model: string
  qwen_model: string
  temperature: number
  max_input_chars: number
  timeout_seconds: number
  updated_by?: string
  updated_at?: string
  provider_labels?: Record<string, string>
  providers?: string[]
}

interface EventOption {
  event_id: string
  canonical_title: string
  start_date: string | null
}

interface PreviewResult {
  summary: string
  points: string[]
  provider: string
  model: string
  elapsed: number
  source_sha256: string
  prompt?: string
}

interface SummaryTarget {
  theme: string
  name: string
  documents: number
  db_path: string
}

interface SummaryVersion {
  version_id: string
  event_id: string
  profile_id: string
  model: string
  summary: string
  status: string
  created_at: string
}

interface PromptProfile {
  profile_id: string
  name: string
  domain: string
  version: number
}

interface JobProgress {
  total: number | null
  scanned: number
  generated: number
  skipped: number
  failed: number
  current_event_id: string
  current_title: string
  updated_at: string
  logs: string[]
}

interface PromptInfo {
  profile_id: string
  profile_name: string
  profiles: { profile_id: string; name: string; domain: string; version: number }[]
  template: string
  provider: string
  provider_label: string
  model: string
  max_input_chars: number
  temperature: number
}

export default function LlmPage(): ReactElement {
  const [config, setConfig] = useState<LLMConfig | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  const [eventId, setEventId] = useState('')
  const [eventOptions, setEventOptions] = useState<EventOption[]>([])
  const [preview, setPreview] = useState<PreviewResult | null>(null)
  const [limit, setLimit] = useState(100)
  const [importance, setImportance] = useState('')
  const [onlyMissing, setOnlyMissing] = useState(true)
  const [dryRun, setDryRun] = useState(false)
  const [targets, setTargets] = useState<SummaryTarget[]>([])
  const [availableModels, setAvailableModels] = useState<{ model: string; count: number }[]>([])
  const [profiles, setProfiles] = useState<PromptProfile[]>([])
  const [themes, setThemes] = useState<string[]>([])
  const [promptProfile, setPromptProfile] = useState('auto')
  const [modelId, setModelId] = useState('')
  const [regeneratePolicy, setRegeneratePolicy] = useState('missing_or_changed')
  const [existingModels, setExistingModels] = useState<string[]>([])
  const [versions, setVersions] = useState<SummaryVersion[]>([])
  const [versionOpen, setVersionOpen] = useState(false)
  const monitor = useJobMonitor()
  const [promptInfo, setPromptInfo] = useState<PromptInfo | null>(null)
  const [showPrompt, setShowPrompt] = useState(false)
  const [promptViewProfile, setPromptViewProfile] = useState('school_event')
  const [showPreviewPrompt, setShowPreviewPrompt] = useState(false)
  const [showLogs, setShowLogs] = useState(false)

  const load = async () => {
    try {
      const response = await api.get('/api/v1/admin/llm/config')
      setConfig(response.data.data)
    } catch {
      setError('模型配置加载失败（需要 admin 权限）')
    }
  }
  useEffect(() => { void load() }, [])

  useEffect(() => {
    api.get('/api/v1/admin/llm/prompt', { params: { profile_id: promptViewProfile } })
      .then((r) => setPromptInfo(r.data.data))
      .catch(() => setPromptInfo(null))
  }, [promptViewProfile])

  useEffect(() => {
    api.get('/api/v1/admin/llm/summary-targets')
      .then((r) => {
        setTargets(r.data.data.themes || [])
        setAvailableModels(r.data.data.models || [])
      })
      .catch(() => setTargets([]))
    api.get('/api/v1/admin/llm/prompt-profiles')
      .then((r) => setProfiles(r.data.data.items || []))
      .catch(() => setProfiles([]))
  }, [])

  useEffect(() => {
    api.get('/api/v1/events', { params: { limit: 200 } })
      .then((r) => setEventOptions(r.data.data.items || []))
      .catch(() => setEventOptions([]))
  }, [])

  const patch = (key: keyof LLMConfig, value: unknown) => {
    setConfig((prev) => (prev ? { ...prev, [key]: value } : prev))
  }

  const save = async () => {
    if (!config) return
    setBusy(true)
    setError('')
    try {
      const payload: Record<string, unknown> = {
        provider: config.provider,
        ollama_url: config.ollama_url,
        ollama_model: config.ollama_model,
        deepseek_api_key: config.deepseek_api_key,
        deepseek_model: config.deepseek_model,
        qwen_model: config.qwen_model,
        temperature: Number(config.temperature),
        max_input_chars: Number(config.max_input_chars),
        timeout_seconds: Number(config.timeout_seconds),
      }
      await api.post('/api/v1/admin/llm/config', payload)
      setMessage('模型配置已保存')
      await load()
    } catch {
      setError('配置保存失败')
    } finally {
      setBusy(false)
    }
  }

  const doPreview = async () => {
    if (!eventId.trim()) return
    setBusy(true)
    setError('')
    setPreview(null)
    setShowPreviewPrompt(false)
    try {
      const response = await api.post('/api/v1/admin/llm/preview', { event_id: eventId.trim() })
      setPreview(response.data.data)
    } catch (err: unknown) {
      setError(describeApiError(err, '摘要预览失败'))
    } finally {
      setBusy(false)
    }
  }

  const loadVersions = async () => {
    if (!eventId) return
    try {
      const response = await api.get(`/api/v1/admin/llm/summary-versions/${eventId}`)
      setVersions(response.data.data.items || [])
      setVersionOpen(true)
    } catch (err: unknown) {
      setError(describeApiError(err, '摘要版本加载失败'))
    }
  }

  const activateVersion = async (versionId: string) => {
    try {
      await api.post(`/api/v1/admin/llm/summary-versions/${versionId}/activate`)
      setMessage('已切换生效摘要版本')
      await loadVersions()
    } catch (err: unknown) {
      setError(describeApiError(err, '版本切换失败'))
    }
  }

  const doGenerate = async () => {
    setBusy(true)
    setError('')
    try {
      const response = await api.post('/api/v1/admin/llm/generate', {
        limit, importance, only_missing: onlyMissing, dry_run: dryRun, background: true,
        theme_slugs: themes, prompt_profile: promptProfile, model_id: modelId,
        regenerate_policy: regeneratePolicy, existing_models: existingModels,
      })
      const data = response.data.data
      monitor.trackJob({ run_id: data.run_id, poll: data.poll })
      setMessage(`生成任务已提交：${data.run_id}；可跳转其他页面，右下角浮窗继续显示进度`)
    } catch (err: unknown) {
      setError(describeApiError(err, '生成任务提交失败'))
    } finally {
      setBusy(false)
    }
  }

  const doCancel = async () => {
    if (!monitor.job) return
    try {
      await monitor.cancel()
      setMessage('已请求取消，当前文档推理完成后生效')
    } catch (err: unknown) {
      setError(describeApiError(err, '取消请求失败'))
    }
  }

  const progress = monitor.progress
  const jobStatus = monitor.status
  const jobParams = monitor.params
  const progressPercent = progress?.total
    ? Math.min(100, Math.round((progress.generated / progress.total) * 100))
    : 0

  if (!config) return <Typography>加载中…</Typography>

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">模型与摘要</Typography>
        <Typography variant="body2" color="text.secondary">
          三种后端任选；摘要含模型与生成时间，默认以草稿保存，不覆盖原始正文
        </Typography>
      </Box>
      <AdminSubNav />
      <GuideNote items={[
        '本地模型默认 Qwen2.5-0.5B-Instruct，另有 ollama、deepseek 可选；API Key 界面掩码显示，保存时填 **** 表示保持原值。',
        '摘要默认以 draft 保存，不覆盖原始正文；正式引用前须逐条对照原文，日期、人名、金额与项目名以原文为准。',
        'max_input_chars 默认 1000，长文会被截断而遗漏后半段；建议先用「单条预览」查看原文指纹与要点，再决定是否批量生成。',
        '模型空闲 600 秒且无活跃推理时自动卸载以释放约 2.2 GB 内存；手动卸载后下次推理需重新加载约 40 秒。',
        '批量生成支持主题多选、模型版本与既有模型筛选；prompt profile 自动路由学校事件与外部参照资料，外部题录/制度/机构人物/预决算使用独立 prompt。',
        '重生成策略：缺失或原文变更（默认）、模型或 profile 不一致、强制全部。每次生成写入版本记录，可回溯与切换。',
        '批量生成与取消都是协作式的：推理中的任务在当前文档完成后才响应取消，最终状态为 cancelled。',
        '任务在服务端运行，页面轮询只负责显示；登录过期或关闭页面不会停止任务，重新登录后可按任务 ID 继续观察。',
      ]} />
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}

      <Paper sx={{ p: 2.5, display: 'grid', gap: 2, maxWidth: 760 }}>
        <Typography variant="h5">模型配置</Typography>
        <TextField
          select label="模型后端" value={config.provider}
          onChange={(e) => patch('provider', e.target.value)} size="small"
        >
          {(config.providers || ['qwen_local', 'ollama', 'deepseek']).map((key) => (
            <MenuItem key={key} value={key}>
              {(config.provider_labels || {})[key] || key}
            </MenuItem>
          ))}
        </TextField>

        {config.provider === 'ollama' && (
          <>
            <TextField label="Ollama 地址" value={config.ollama_url} onChange={(e) => patch('ollama_url', e.target.value)} size="small" />
            <TextField label="Ollama 模型" value={config.ollama_model} onChange={(e) => patch('ollama_model', e.target.value)} size="small" helperText="本机需先运行 ollama serve 并拉取模型，如 qwen2.5:0.5b" />
          </>
        )}
        {config.provider === 'deepseek' && (
          <>
            <TextField label="DeepSeek API Key" type="password" value={config.deepseek_api_key} onChange={(e) => patch('deepseek_api_key', e.target.value)} size="small" helperText="保存后仅显示掩码；留空表示保持原值" />
            <TextField label="DeepSeek 模型" value={config.deepseek_model} onChange={(e) => patch('deepseek_model', e.target.value)} size="small" />
          </>
        )}
        {config.provider === 'qwen_local' && (
          <TextField label="Qwen 模型路径 / HuggingFace ID" value={config.qwen_model} onChange={(e) => patch('qwen_model', e.target.value)} size="small" helperText="如 Qwen/Qwen2.5-0.5B-Instruct；首次使用需下载权重，torch/transformers 必需" />
        )}

        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
          <TextField label="温度" type="number" value={config.temperature} onChange={(e) => patch('temperature', e.target.value)} size="small" sx={{ width: 110 }} />
          <TextField label="最大输入字数" type="number" value={config.max_input_chars} onChange={(e) => patch('max_input_chars', e.target.value)} size="small" sx={{ width: 150 }} />
          <TextField label="超时（秒）" type="number" value={config.timeout_seconds} onChange={(e) => patch('timeout_seconds', e.target.value)} size="small" sx={{ width: 130 }} />
        </Box>
        <Button variant="contained" disabled={busy} onClick={() => void save()} sx={{ justifySelf: 'start' }}>保存配置</Button>
        <Typography variant="caption" color="text.secondary">
          最近更新：{config.updated_at || '—'} · {config.updated_by || '—'}
        </Typography>
      </Paper>

      <Paper sx={{ p: 2.5, display: 'grid', gap: 1.5, maxWidth: 760 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
          <Typography variant="h5">提示词模板</Typography>
          <TextField
            select label="查看 profile" size="small" sx={{ minWidth: 200 }}
            value={promptViewProfile}
            onChange={(e) => setPromptViewProfile(e.target.value)}
          >
            <MenuItem value="legacy">旧版单份提示词</MenuItem>
            {(promptInfo?.profiles || profiles).map((item) => (
              <MenuItem key={item.profile_id} value={item.profile_id}>
                {item.name}
              </MenuItem>
            ))}
          </TextField>
          <Button size="small" onClick={() => setShowPrompt((v) => !v)}>
            {showPrompt ? '收起' : '查看模板'}
          </Button>
        </Box>
        {promptInfo && (
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            <Chip size="small" color="primary" variant="outlined" label={promptInfo.profile_name} />
            <Chip size="small" label={promptInfo.provider_label || promptInfo.provider} />
            <Chip size="small" variant="outlined" label={promptInfo.model || '—'} />
            <Chip size="small" variant="outlined" label={`输入上限 ${promptInfo.max_input_chars}`} />
            <Chip size="small" variant="outlined" label={`温度 ${promptInfo.temperature}`} />
          </Box>
        )}
        {showPrompt && promptInfo && (
          <Box
            component="pre"
            sx={{
              m: 0, p: 2, maxHeight: 320, overflow: 'auto',
              bgcolor: 'var(--jw-code-bg)', borderRadius: 2,
              fontFamily: 'monospace', fontSize: 12, lineHeight: 1.7,
              whiteSpace: 'pre-wrap', wordBreak: 'break-word',
            }}
          >
            {promptInfo.template}
          </Box>
        )}
      </Paper>

      <Paper sx={{ p: 2.5, display: 'grid', gap: 2, maxWidth: 760 }}>
        <Typography variant="h5">单条预览（不写库）</Typography>
        <Autocomplete
          options={eventOptions}
          getOptionLabel={(option) => `${option.canonical_title}（${option.event_id.slice(0, 8)}…）`}
          isOptionEqualToValue={(option, value) => option.event_id === value.event_id}
          onChange={(_event, value) => setEventId(value?.event_id || '')}
          renderInput={(params) => (
            <TextField {...params} label="从事件列表选择（按标题搜索）" size="small" />
          )}
        />
        <Button size="small" disabled={!eventId} onClick={() => void loadVersions()}>摘要版本</Button>
        <Box sx={{ display: 'flex', gap: 1.5 }}>
          <TextField
            label="事件 ID（可粘贴图谱ID）"
            value={eventId}
            onChange={(e) => setEventId(e.target.value)}
            size="small"
            sx={{ flexGrow: 1 }}
            helperText="ID 来自事件时间轴/详情/人物详情中的「图谱ID」；预览按 event_id 精确匹配事件来源"
          />
          <Button variant="outlined" disabled={busy || !eventId.trim()} onClick={() => void doPreview()}>生成预览</Button>
        </Box>
        {preview && (
          <Box sx={{ display: 'grid', gap: 1 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
              <Chip size="small" label={preview.provider} />
              <Chip size="small" variant="outlined" label={preview.model} />
              <Chip size="small" variant="outlined" label={`${preview.elapsed}s`} />
            </Box>
            <Typography variant="body2" sx={{ p: 2, bgcolor: 'var(--jw-code-bg)', borderRadius: 2 }}>
              {preview.summary}
            </Typography>
            {preview.prompt && (
              <>
                <Button size="small" sx={{ justifySelf: 'start' }} onClick={() => setShowPreviewPrompt((v) => !v)}>
                  {showPreviewPrompt ? '收起本次提示词' : '查看本次提示词'}
                </Button>
                {showPreviewPrompt && (
                  <Box
                    component="pre"
                    sx={{
                      m: 0, p: 2, maxHeight: 320, overflow: 'auto',
                      bgcolor: 'var(--jw-code-bg)', borderRadius: 2,
                      fontFamily: 'monospace', fontSize: 12, lineHeight: 1.7,
                      whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                    }}
                  >
                    {preview.prompt}
                  </Box>
                )}
              </>
            )}
            <Typography variant="caption" color="text.secondary">要点：{preview.points.join(' · ')}</Typography>
            <Typography variant="caption" color="text.secondary">原文指纹：{preview.source_sha256.slice(0, 24)}…</Typography>
          </Box>
        )}
      </Paper>

      <Paper sx={{ p: 2.5, display: 'grid', gap: 2, maxWidth: 760 }}>
        <Typography variant="h5">批量生成摘要</Typography>
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
          <TextField
            label="处理条数" type="number" value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
            size="small" sx={{ width: 130 }}
            helperText="上限 20000；大批量耗时较长"
          />
          <TextField select label="重要性" value={importance} onChange={(e) => setImportance(e.target.value)} size="small" sx={{ minWidth: 130 }}>
            <MenuItem value="">全部</MenuItem>
            <MenuItem value="S">S</MenuItem>
            <MenuItem value="A">A</MenuItem>
            <MenuItem value="B">B</MenuItem>
            <MenuItem value="C">C</MenuItem>
          </TextField>
          <TextField select label="主题库（空=全部）" value={themes} onChange={(e) => setThemes(typeof e.target.value === 'string' ? e.target.value.split(',') : e.target.value)} SelectProps={{ multiple: true }} sx={{ minWidth: 220 }}>
            {targets.map((item) => <MenuItem key={item.theme} value={item.theme}>{item.name}（{item.documents}）</MenuItem>)}
          </TextField>
          <TextField select label="Prompt profile" value={promptProfile} onChange={(e) => setPromptProfile(e.target.value)} sx={{ minWidth: 170 }}>
            <MenuItem value="auto">自动路由</MenuItem>
            {profiles.map((item) => <MenuItem key={item.profile_id} value={item.profile_id}>{item.name}</MenuItem>)}
          </TextField>
          <TextField label="目标模型版本" value={modelId} onChange={(e) => setModelId(e.target.value)} size="small" sx={{ width: 170 }} helperText="留空用配置默认" />
          <TextField select label="重生成策略" value={regeneratePolicy} onChange={(e) => setRegeneratePolicy(e.target.value)} sx={{ minWidth: 180 }}>
            <MenuItem value="missing_or_changed">缺失或原文变更</MenuItem>
            <MenuItem value="model_differs">模型/profile 不一致</MenuItem>
            <MenuItem value="force_all">强制全部</MenuItem>
          </TextField>
          <TextField select label="当前模型筛选" value={existingModels} onChange={(e) => setExistingModels(typeof e.target.value === 'string' ? e.target.value.split(',') : e.target.value)} SelectProps={{ multiple: true }} sx={{ minWidth: 200 }}>
            {availableModels.map((item) => <MenuItem key={item.model} value={item.model}>{item.model}（{item.count}）</MenuItem>)}
          </TextField>
          <FormControlLabel control={<Checkbox checked={onlyMissing} onChange={(e) => setOnlyMissing(e.target.checked)} />} label="仅处理缺失/原文变更" />
          <FormControlLabel control={<Checkbox checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />} label="试运行（不写库）" />
          <Button variant="contained" disabled={busy} onClick={() => void doGenerate()}>提交后台任务</Button>
        </Box>
        {monitor.job && <Typography variant="caption" color="text.secondary">任务 {monitor.job.run_id} · 状态 {jobStatus}</Typography>}
      </Paper>

      {monitor.job && (
        <Paper sx={{ p: 2.5, display: 'grid', gap: 1.5, maxWidth: 760 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            <Typography variant="h5">任务进度</Typography>
            <Chip size="small" label={jobStatus} color={jobStatus === 'done' ? 'success' : jobStatus === 'failed' ? 'error' : 'default'} />
            <Box sx={{ ml: 'auto' }}>
              <Button size="small" disabled={jobStatus === 'done' || jobStatus === 'failed'} onClick={() => void doCancel()}>
                请求取消
              </Button>
            </Box>
          </Box>
          {progress?.total ? (
            <Box>
              <LinearProgress variant="determinate" value={progressPercent} />
              <Typography variant="caption" color="text.secondary">
                已生成 {progress.generated} / {progress.total}（{progressPercent}%）
              </Typography>
            </Box>
          ) : (
            <LinearProgress />
          )}
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            <Chip size="small" variant="outlined" label={`扫描 ${progress?.scanned ?? 0}`} />
            <Chip size="small" variant="outlined" label={`跳过 ${progress?.skipped ?? 0}`} />
            <Chip size="small" variant="outlined" color={progress?.failed ? 'warning' : 'default'} label={`失败 ${progress?.failed ?? 0}`} />
            <Chip size="small" variant="outlined" label={`更新 ${progress?.updated_at || '—'}`} />
          </Box>
          {progress?.current_title && (
            <Typography variant="body2">
              当前事件：{progress.current_title}
              {progress.current_event_id && (
                <Typography component="span" variant="caption" color="text.secondary" sx={{ ml: 1, fontFamily: 'monospace' }}>
                  {progress.current_event_id}
                </Typography>
              )}
            </Typography>
          )}
          {jobParams && (
            <Box sx={{ display: 'grid', gap: 0.5 }}>
              <Typography variant="caption" color="text.secondary">提交参数</Typography>
              <Box
                component="pre"
                sx={{
                  m: 0, p: 1.5, maxHeight: 180, overflow: 'auto',
                  bgcolor: 'var(--jw-code-bg)', borderRadius: 2,
                  fontFamily: 'monospace', fontSize: 11, lineHeight: 1.6,
                  whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                }}
              >
                {JSON.stringify(jobParams, null, 2)}
              </Box>
            </Box>
          )}
          <Button size="small" sx={{ justifySelf: 'start' }} onClick={() => setShowLogs((v) => !v)}>
            {showLogs ? '收起日志' : `查看日志（${progress?.logs?.length || 0}）`}
          </Button>
          {showLogs && (
            <Box
              component="pre"
              sx={{
                m: 0, p: 1.5, maxHeight: 240, overflow: 'auto',
                bgcolor: 'var(--jw-code-bg)', borderRadius: 2,
                fontFamily: 'monospace', fontSize: 11, lineHeight: 1.7,
                whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              }}
            >
              {(progress?.logs || []).join('\n') || '暂无日志'}
            </Box>
          )}
        </Paper>
      )}
      <Dialog open={versionOpen} onClose={() => setVersionOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle>摘要版本历史</DialogTitle>
        <DialogContent>
          <Table size="small">
            <TableHead><TableRow>
              <TableCell>时间</TableCell><TableCell>Profile</TableCell><TableCell>模型</TableCell>
              <TableCell>状态</TableCell><TableCell>摘要</TableCell><TableCell>操作</TableCell>
            </TableRow></TableHead>
            <TableBody>
              {versions.map((item) => (
                <TableRow key={item.version_id}>
                  <TableCell>{item.created_at}</TableCell>
                  <TableCell>{item.profile_id}</TableCell>
                  <TableCell>{item.model}</TableCell>
                  <TableCell>{item.status}</TableCell>
                  <TableCell>{item.summary.slice(0, 80)}</TableCell>
                  <TableCell>
                    <Button size="small" disabled={item.status === 'active'} onClick={() => void activateVersion(item.version_id)}>设为生效</Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </DialogContent>
        <DialogActions><Button onClick={() => setVersionOpen(false)}>关闭</Button></DialogActions>
      </Dialog>
    </Box>
  )
}
