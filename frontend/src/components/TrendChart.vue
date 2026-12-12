<script setup lang="ts">
import { computed } from 'vue'

export interface TrendSeries {
  key: string
  label: string
  color: string
  max?: number
  suffix?: string
}

type TrendPoint = { label: string; [key: string]: string | number | null }
const props = defineProps<{
  points: TrendPoint[]
  series: TrendSeries[]
  emptyText?: string
}>()

const width = 680
const height = 236
const plot = { left: 34, right: 18, top: 20, bottom: 42 }
const plotWidth = width - plot.left - plot.right
const plotHeight = height - plot.top - plot.bottom

function numeric(point: TrendPoint, key: string) {
  const value = point[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}
function seriesMax(item: TrendSeries) {
  if (item.max) return item.max
  const values = props.points.map((point) => numeric(point, item.key)).filter((value): value is number => value !== null)
  return Math.max(1, ...values)
}
function x(index: number) {
  return plot.left + (props.points.length <= 1 ? plotWidth / 2 : index * plotWidth / (props.points.length - 1))
}
function y(value: number, item: TrendSeries) {
  return plot.top + plotHeight - Math.min(Math.max(value / seriesMax(item), 0), 1) * plotHeight
}
function path(item: TrendSeries) {
  return props.points.map((point, index) => {
    const value = numeric(point, item.key)
    return value === null ? null : `${x(index).toFixed(1)},${y(value, item).toFixed(1)}`
  }).filter(Boolean).join(' ')
}
function display(value: number | null, item: TrendSeries) {
  return value === null ? '—' : `${Number.isInteger(value) ? value : value.toFixed(1)}${item.suffix ?? ''}`
}
function shortLabel(label: string) { return label.length > 8 ? `${label.slice(0, 7)}…` : label }
const labelIndexes = computed(() => {
  if (props.points.length <= 6) return props.points.map((_item, index) => index)
  return [...new Set([0, Math.round((props.points.length - 1) / 3), Math.round((props.points.length - 1) * 2 / 3), props.points.length - 1])]
})
</script>

<template>
  <div v-if="points.length" class="trend-chart">
    <div class="legend"><span v-for="item in series" :key="item.key"><i :style="{ background: item.color }" />{{ item.label }} <strong>{{ display(numeric(points[points.length - 1], item.key), item) }}</strong></span></div>
    <svg :viewBox="`0 0 ${width} ${height}`" role="img" aria-label="趋势折线图">
      <line v-for="ratio in [0, .25, .5, .75, 1]" :key="ratio" :x1="plot.left" :x2="width - plot.right" :y1="plot.top + plotHeight * ratio" :y2="plot.top + plotHeight * ratio" class="grid-line" />
      <template v-for="item in series" :key="item.key">
        <polyline v-if="path(item)" :points="path(item)" fill="none" :stroke="item.color" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
        <template v-for="(point, index) in points" :key="`${item.key}-${index}`">
          <circle v-if="numeric(point, item.key) !== null" :cx="x(index)" :cy="y(numeric(point, item.key)!, item)" r="4" :fill="item.color" stroke="#fff" stroke-width="2">
            <title>{{ point.label }} · {{ item.label }}：{{ display(numeric(point, item.key), item) }}</title>
          </circle>
        </template>
      </template>
      <text v-for="index in labelIndexes" :key="index" :x="x(index)" :y="height - 14" text-anchor="middle" class="axis-label">{{ shortLabel(points[index].label) }}</text>
    </svg>
    <p>各指标按自身量程显示，悬停数据点可查看准确数值。</p>
  </div>
  <div v-else class="chart-empty">{{ emptyText ?? '暂无足够数据，产生两次以上记录后趋势会更直观。' }}</div>
</template>

<style scoped>
.trend-chart{padding:0 18px 14px}.legend{display:flex;flex-wrap:wrap;gap:8px 16px;min-height:28px}.legend span{display:flex;align-items:center;gap:6px;color:#66758a;font-size:10px}.legend i{width:9px;height:9px;border-radius:50%}.legend strong{color:#263650}.trend-chart svg{display:block;width:100%;min-height:190px;overflow:visible}.grid-line{stroke:#e9edf4;stroke-width:1}.axis-label{fill:#8a96a8;font-size:9px}.trend-chart>p{margin:0;color:#9aa4b3;font-size:9px}.chart-empty{display:grid;place-items:center;min-height:230px;padding:22px;color:#929dad;font-size:11px;text-align:center}
</style>
