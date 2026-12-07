import type { ReactElement } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Chip, Table, TableBody,
  TableCell, TableHead, TableRow, Typography,
} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useAppTheme } from '../context/ThemeContext'

interface Props {
  expanded: boolean
  onChange: () => void
}

const TIERS = [
  {
    level: 'S',
    name: '标准 / 默认',
    meaning: '常规归档材料；新主题未人工评估前一律登记为此级。',
    examples: '校园信息、学院新闻、教研科研、教务信息等栏目文章',
    advice: '作为基线证据；关键事实不宜仅凭 S 级单独定论。',
  },
  {
    level: 'A',
    name: '权威 / 一手',
    meaning: '学校正式发文、任前公示、党委或领导班子报告、政府批复等一手材料。',
    examples: '校务公告、校务公开（公示）、正式通知与批复',
    advice: '同一事实同时存在多级证据时，优先采用 A 级。',
  },
  {
    level: 'B',
    name: '佐证 / 次级',
    meaning: '权威纪实、画册、经验汇编、行业协会公开资料、校领导述职。',
    examples: '纪实汇编、领导述职述廉报告、协会官网介绍',
    advice: 'A 级缺失时采用，并注明来源与发布机构。',
  },
  {
    level: 'C',
    name: '参考 / 线索',
    meaning: '编年记述、校史回忆性记录、部门主管述职等次级材料。',
    examples: '部门主管述职、个人总结、回忆性记录',
    advice: '仅作线索或补充，关键结论需 A/B 级互证。',
  },
]

export default function EvidenceTierHelp({ expanded, onChange }: Props): ReactElement {
  const { tokens } = useAppTheme()
  return (
    <Accordion
      disableGutters
      expanded={expanded}
      onChange={onChange}
      sx={{
        bgcolor: tokens.noteBg,
        border: '1px solid',
        borderColor: tokens.noteBorder,
        borderLeft: `4px solid ${tokens.noteTitle}`,
        borderRadius: '8px !important',
        boxShadow: 'none',
        '&:before': { display: 'none' },
      }}
    >
      <AccordionSummary expandIcon={<ExpandMoreIcon />}>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          证据级说明（S / A / B / C 各选项含义）
        </Typography>
      </AccordionSummary>
      <AccordionDetails sx={{ pt: 0 }}>
        <Table size="small" sx={{ bgcolor: tokens.panelBg }}>
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700 }}>级别</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>名称</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>含义</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>典型来源</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>使用建议</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {TIERS.map((item) => (
              <TableRow key={item.level} hover>
                <TableCell><Chip size="small" label={item.level} color={item.level === 'A' ? 'primary' : 'default'} /></TableCell>
                <TableCell>{item.name}</TableCell>
                <TableCell>{item.meaning}</TableCell>
                <TableCell>{item.examples}</TableCell>
                <TableCell>{item.advice}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
          注意：证据级（来源可靠性）与事件「重要性」（S/A/B，事件显著程度）是两套独立字段；此处 S 表示默认/标准级，不表示比 A 更高。修改后新级别会下推到该主题全部来源记录，事件详情可逐条查看。
        </Typography>
      </AccordionDetails>
    </Accordion>
  )
}
