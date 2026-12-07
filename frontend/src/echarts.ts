/** ECharts 按需注册：只引入本站实际使用的图表与组件，避免全量包（约 1.1 MB）。 */
import * as echarts from 'echarts/core'
import { BarChart, GraphChart, LineChart, PieChart } from 'echarts/charts'
import {
  GridComponent, LegendComponent, TitleComponent, TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  BarChart, GraphChart, LineChart, PieChart,
  GridComponent, LegendComponent, TitleComponent, TooltipComponent,
  CanvasRenderer,
])

export default echarts
export type { EChartsType } from 'echarts/core'
export type { EChartsOption } from 'echarts'
