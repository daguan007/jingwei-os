import { useState, type ReactElement } from 'react'
import {
  Box, Button, Chip, Divider, Drawer, IconButton, Typography,
} from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import { useAppTheme } from '../context/ThemeContext'

const STEPS: { title: string; detail: string }[] = [
  {
    title: '1 · 目录发现',
    detail: '扫描 ARCHIVE_ROOT，跳过隐藏目录与 browser/system/.workbuddy 等；要求存在 db/*.sqlite3 且含 announcements 表。目录签名变化时自动刷新缓存，无需重启服务。',
  },
  {
    title: '2 · 注册过滤',
    detail: '读取事件库 source_themes：只有已登记且 enabled=1 的主题参与同步；新发现主题自动登记但默认禁用，需先试运行再人工启用。',
  },
  {
    title: '3 · 指纹比对',
    detail: '以 source_url 为稳定键（数据库自增 id 在整库重建时会变化），用标题＋发布者＋发布时间＋正文哈希的组合指纹判定新增 / 变更 / 失效 / 无变化四类。',
  },
  {
    title: '4 · 事件抽取',
    detail: 'normalize_dates → classify → canonical_title / stable_event_id → make_event；名册命中生成人物角色边，未命中或角色未定只进复核队列。',
  },
  {
    title: '5 · 证据级下推',
    detail: '主题注册表的 evidence_tier（S/A/B/C）在同步时写入每条 event_occurrences.evidence_tier，并进入复核 payload；修改后立即回填该主题已有来源记录。',
  },
  {
    title: '6 · 入库与关联',
    detail: 'upsert_event 建事件，add_occurrence 记来源（source_count 按实际插入递增），同批次按系列补关系边，避免 O(n²) 全库比较。',
  },
  {
    title: '7 · 对账与报告',
    detail: '按同一 event_id 算法比较期望与实际事件集合，差异率超阈值告警；结果写 sync_report.json / reconcile_report.json 并留审计日志。',
  },
]

export default function AdapterDrawer(): ReactElement {
  const [open, setOpen] = useState(false)
  const { tokens } = useAppTheme()

  return (
    <>
      <Box className="adapter-fab" sx={{ position: 'fixed', right: 24, bottom: 24, zIndex: 1200 }}>
        <Button
          variant="contained"
          size="small"
          onClick={() => setOpen(true)}
          sx={{ boxShadow: 4 }}
        >
          适配器说明
        </Button>
      </Box>
      <Drawer anchor="right" open={open} onClose={() => setOpen(false)}>
        <Box sx={{ width: { xs: 340, sm: 460 }, p: 3, display: 'grid', gap: 2 }} role="presentation">
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="h5" sx={{ flexGrow: 1 }}>适配器流程与逻辑</Typography>
            <IconButton size="small" onClick={() => setOpen(false)} aria-label="关闭">
              <CloseIcon fontSize="small" />
            </IconButton>
          </Box>

          <Box sx={{ p: 1.5, borderRadius: 2, bgcolor: tokens.noteBg, border: '1px solid', borderColor: tokens.noteBorder }}>
            <Typography variant="body2" color="text.secondary">
              当前版本所有主题的 <code>adapter</code> 均为 <strong>generic</strong>，代码中<strong>没有</strong>按 adapter 分派的处理策略；该字段与 <code>field_map_version</code>、<code>rule_pack</code>、<code>manifest_sha256</code> 一样是预留配置位，预留给设计说明书 5.3「主题适配器接口」描述的未来字段映射版本。实际差异由归档库的统一 <code>announcements</code> 表结构吸收。
            </Typography>
          </Box>

          <Typography variant="h6">同步主流程</Typography>
          {STEPS.map((step) => (
            <Box key={step.title}>
              <Typography variant="subtitle2">{step.title}</Typography>
              <Typography variant="body2" color="text.secondary">{step.detail}</Typography>
            </Box>
          ))}

          <Divider />
          <Typography variant="h6">注册表字段</Typography>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
            {['adapter', 'field_map_version', 'rule_pack', 'manifest_sha256'].map((field) => (
              <Chip key={field} size="small" variant="outlined" label={field} />
            ))}
          </Box>
          <Typography variant="body2" color="text.secondary">
            <code>POST /themes/register</code> 是 UPSERT：只传 theme 与 enabled 会把 name/adapter/evidence_tier 覆盖成默认值。因此界面的「启用/停用」会回填原字段，「证据级」使用专用端点 <code>POST /themes/evidence-tier</code>，均不会误改其它配置。
          </Typography>

          <Typography variant="caption" color="text.secondary">
            依据：详细设计说明书 5.3 · 代码 app/repositories/archive.py、app/domain/sync.py、app/domain/extraction/pipeline.py、app/api/v1/sync.py
          </Typography>
        </Box>
      </Drawer>
    </>
  )
}
