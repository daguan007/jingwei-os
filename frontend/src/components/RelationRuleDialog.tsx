import { useState, type ReactElement } from 'react'
import {
  Box, Button, Chip, Dialog, DialogActions, DialogContent,
  DialogTitle, Paper, Table, TableBody, TableCell, TableHead, TableRow,
  Typography,
} from '@mui/material'
import { HelpOutline } from '@mui/icons-material'
import { useAppTheme } from '../context/ThemeContext'

const RULES = [
  {
    condition: '两者 series_id 相同且非空',
    type: 'series_of',
    confidence: '0.85',
    status: 'auto',
  },
  {
    condition: '标题相似度 ≥ 0.7 且日期间隔 ≤ 30 天（或间隔未知）',
    type: 'same_as',
    confidence: '相似度值 0.7–1.0',
    status: '≥0.8 为 auto，其余 pending',
  },
]

const NOTES = [
  '触发时机：全量重建（ExtractionPipeline.run）与增量同步（SyncService._build_relations）使用完全相同的规则。',
  '前置信息：每条事件有稳定 event_id、规范标题、发生期与 series_id。series_id 由 23 条系列规则从标题与正文前 2000 字匹配得出，如“校庆50周年系列”“校运会”“技能节”“公开课与教研”。',
  '相似度用 difflib.SequenceMatcher 比较规范标题；日期间隔按 start_date 的前 10 位解析。精度为“月”的日期无法解析，视为间隔未知，会跳过 30 天约束。',
  '分组策略：先按 series_id 分组，无系列的按事件类别分组，每组最多取前 80 条两两比较。因此关联主要在同系列或同类别内产生，跨类别相似事件不会被连接。',
  '幂等性：relation_id = sha256(from|to|type)[:32]，写入用 INSERT OR IGNORE；重复同步不会产生重复边，也不会覆盖人工复核后的状态。',
  '每条边保留 evidence_quote 与 source_url，可在事件详情或关系图谱中回链原文。图谱以中心节点展开 1—2 层、最多 200 个节点。',
]

const LIMITS = [
  '代码注释提到 contains / co_occurs，但实际只生成 series_of 与 same_as 两类。',
  'pending 弱关联只标记状态，尚未写入复核队列，复核工作台暂不能确认它们。',
  'series 表目前为空，系列仅以 events.series_id 字段存在，没有独立的系列元数据。',
  '每组 80 条上限可能截断大型系列，使后半段事件之间缺少关联。',
]

interface Props {
  label?: string
  size?: 'small' | 'medium'
}

export default function RelationRuleDialog({
  label = '关联规则说明', size = 'small',
}: Props): ReactElement {
  const [open, setOpen] = useState(false)
  const { tokens } = useAppTheme()

  return (
    <>
      <Button
        size={size}
        startIcon={<HelpOutline />}
        onClick={() => setOpen(true)}
        sx={{ p: 0, minWidth: 0 }}
      >
        {label}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        maxWidth="md"
        fullWidth
        disableEnforceFocus
        sx={{ zIndex: 1500 }}
        PaperProps={{ role: 'dialog', sx: { zIndex: 1501 } }}
      >
        <DialogTitle sx={{ fontSize: 20, fontWeight: 650 }}>
          事件关联是如何建立的
        </DialogTitle>
        <DialogContent dividers>
          <Box sx={{ display: 'grid', gap: 2 }}>
            <Paper sx={{ p: 1.8, bgcolor: tokens.noteBg, border: '1px solid', borderColor: tokens.noteBorder, borderLeft: `4px solid ${tokens.noteTitle}` }}>
              <Typography variant="caption" sx={{ color: tokens.noteTitle, fontWeight: 700 }}>
                规则来源：后端 domain/extraction/relations.py 与 domain/sync.py
              </Typography>
              <Table size="small" sx={{ mt: 1 }}>
                <TableHead>
                  <TableRow>
                    <TableCell>判定条件</TableCell>
                    <TableCell>关系类型</TableCell>
                    <TableCell>置信度</TableCell>
                    <TableCell>状态</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {RULES.map((row) => (
                    <TableRow key={row.type}>
                      <TableCell>{row.condition}</TableCell>
                      <TableCell><Chip size="small" label={row.type} /></TableCell>
                      <TableCell>{row.confidence}</TableCell>
                      <TableCell>{row.status}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Paper>

            <Box>
              <Typography variant="h5" gutterBottom>处理逻辑</Typography>
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {NOTES.map((item, index) => (
                  <Typography component="li" variant="body2" key={index} sx={{ lineHeight: 1.9, mb: 0.6 }}>
                    {item}
                  </Typography>
                ))}
              </Box>
            </Box>

            <Box>
              <Typography variant="h5" gutterBottom>已知局限</Typography>
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {LIMITS.map((item, index) => (
                  <Typography component="li" variant="body2" color="text.secondary" key={index} sx={{ lineHeight: 1.9, mb: 0.5 }}>
                    {item}
                  </Typography>
                ))}
              </Box>
            </Box>
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>关闭</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
