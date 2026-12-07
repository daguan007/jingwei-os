import { useEffect, useRef, type ReactElement } from 'react'
import echarts, { type EChartsOption, type EChartsType } from '../echarts'
import { useAppTheme } from '../context/ThemeContext'

interface Props {
  option: EChartsOption
  height?: number
}

/** 轻量 ECharts 容器；option 由调用方按当前主题 tokens 生成。 */
export default function EChart({ option, height = 260 }: Props): ReactElement {
  const ref = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType | null>(null)
  const { themeName } = useAppTheme()

  useEffect(() => {
    if (!ref.current) return
    chart.current = echarts.init(ref.current, undefined, { renderer: 'canvas' })
    const onResize = () => chart.current?.resize()
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      chart.current?.dispose()
      chart.current = null
    }
  }, [])

  useEffect(() => {
    chart.current?.setOption(option, true)
  }, [option, themeName])

  return <div ref={ref} style={{ width: '100%', height }} />
}
