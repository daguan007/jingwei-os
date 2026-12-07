import type { ReactElement } from 'react'
import { Box, Paper, Typography } from '@mui/material'
import { useAppTheme } from '../context/ThemeContext'

interface Props {
  title?: string
  items: string[]
  dense?: boolean
}

/** 统一的数据来源/关联逻辑说明块：配色明显区别于正文与代码块。 */
export default function DataNote({
  title = '数据说明', items, dense = false,
}: Props): ReactElement {
  const { tokens } = useAppTheme()
  return (
    <Paper
      sx={{
        p: dense ? 1.4 : 1.9,
        bgcolor: tokens.noteBg,
        border: '1px solid',
        borderColor: tokens.noteBorder,
        borderLeft: `4px solid ${tokens.noteTitle}`,
      }}
    >
      <Typography
        variant="caption"
        sx={{
          fontWeight: 700, letterSpacing: '.06em',
          color: tokens.noteTitle,
        }}
      >
        说明 · {title}
      </Typography>
      <Box component="ul" sx={{ m: 0, pl: 2, mt: 0.7 }}>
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
    </Paper>
  )
}
