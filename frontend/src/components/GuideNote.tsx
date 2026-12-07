import type { ReactElement } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Box, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useAppTheme } from '../context/ThemeContext'

interface Props {
  title?: string
  items: string[]
  defaultExpanded?: boolean
  dense?: boolean
}

/** 页面统一的可收起“使用与逻辑说明”块，默认收起，配色与 DataNote 一致。 */
export default function GuideNote({
  title = '使用与逻辑说明', items, defaultExpanded = false, dense = false,
}: Props): ReactElement {
  const { tokens } = useAppTheme()
  return (
    <Accordion
      disableGutters
      defaultExpanded={defaultExpanded}
      sx={{
        bgcolor: tokens.noteBg,
        border: '1px solid',
        borderColor: tokens.noteBorder,
        borderLeft: `4px solid ${tokens.noteTitle}`,
        borderRadius: '8px !important',
        boxShadow: 'none',
        '&:before': { display: 'none' },
        '& .MuiAccordionSummary-root': { minHeight: dense ? 32 : 40 },
        '& .MuiAccordionSummary-content': { my: 0.8 },
      }}
    >
      <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: dense ? 1 : 1.8 }}>
        <Typography
          variant="caption"
          sx={{ fontWeight: 700, letterSpacing: '.06em', color: tokens.noteTitle }}
        >
          说明 · {title}
        </Typography>
      </AccordionSummary>
      <AccordionDetails sx={{ px: dense ? 1 : 1.8, pt: 0, pb: dense ? 1 : 1.6 }}>
        <Box component="ul" sx={{ m: 0, pl: 2 }}>
          {items.map((item, index) => (
            <Typography
              component="li"
              variant="caption"
              key={index}
              sx={{ lineHeight: 1.85, color: tokens.noteText }}
            >
              {item}
            </Typography>
          ))}
        </Box>
      </AccordionDetails>
    </Accordion>
  )
}
