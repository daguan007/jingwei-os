import { useState, type ReactElement } from 'react'
import { Button } from '@mui/material'
import { useSelector } from 'react-redux'
import type { RootState } from '../store'
import FeedbackDialog from './FeedbackDialog'

interface Props {
  targetType: 'article' | 'event' | 'report' | 'person'
  targetId: string
  targetTheme?: string
  targetTitle?: string
  targetUrl?: string
}

export default function FeedbackEntry(props: Props): ReactElement | null {
  const authenticated = useSelector((state: RootState) => state.auth.authenticated)
  const [open, setOpen] = useState(false)

  if (!authenticated) return null

  return (
    <>
      <Button size="small" sx={{ justifySelf: 'start' }} onClick={() => setOpen(true)}>
        提交校正 / 补充
      </Button>
      <FeedbackDialog open={open} onClose={() => setOpen(false)} {...props} />
    </>
  )
}
