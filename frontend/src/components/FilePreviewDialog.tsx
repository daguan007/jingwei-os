import { type ReactElement } from 'react'
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material'

interface Props {
  open: boolean
  url: string
  name: string
  onClose: () => void
}

export default function FilePreviewDialog({ open, url, name, onClose }: Props): ReactElement {
  return (
    <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth
      PaperProps={{ sx: { height: '88vh' } }}>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        <Typography variant="subtitle1" sx={{ flexGrow: 1 }}>在线预览 · {name}</Typography>
      </DialogTitle>
      <DialogContent dividers sx={{ p: 0, bgcolor: 'background.default' }}>
        <Box component="iframe" src={url} title={name}
          style={{ width: '100%', height: '100%', border: 0, background: 'white' }} />
      </DialogContent>
      <DialogActions>
        <Button href={url} target="_blank" rel="noopener noreferrer">新窗口打开</Button>
        <Button onClick={onClose}>关闭</Button>
      </DialogActions>
    </Dialog>
  )
}
