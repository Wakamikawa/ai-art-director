import React from 'react'

const DIMENSIONS: Array<{ key: string; label: string }> = [
  { key: 'proportion', label: '建筑比例' },
  { key: 'exaggeration', label: '夸张变形' },
  { key: 'render_style', label: '光影画法' },
  { key: 'palette', label: '色彩色板' },
  { key: 'materials', label: '材质质感' },
  { key: 'content_completeness', label: '内容齐全' },
  { key: 'layout_match', label: '布局吻合' },
  { key: 'projection', label: '透视/轴测' },
  { key: 'artifacts', label: '画面洁净' },
]

export const RadarChart: React.FC<{ scores: Record<string, number> }> = ({ scores }) => {
  const size = 240
  const cx = size / 2
  const cy = size / 2
  const rMax = 82
  const n = DIMENSIONS.length

  const pointAt = (idx: number, ratio: number) => {
    const angle = (Math.PI * 2 * idx) / n - Math.PI / 2
    return [cx + rMax * ratio * Math.cos(angle), cy + rMax * ratio * Math.sin(angle)]
  }

  const dataPts = DIMENSIONS.map((d, i) => {
    const val = Math.max(0, Math.min(10, Number(scores[d.key] ?? 0)))
    return pointAt(i, val / 10)
  })
  const polygonStr = dataPts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')

  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="mx-auto w-full max-w-[240px]">
      {[0.25, 0.5, 0.75, 1].map((lv) => (
        <polygon
          key={lv}
          points={DIMENSIONS.map((_, i) => pointAt(i, lv).map((v) => v.toFixed(1)).join(',')).join(' ')}
          fill="none"
          stroke="currentColor"
          strokeOpacity={0.16}
          strokeWidth={1}
        />
      ))}
      {DIMENSIONS.map((d, i) => {
        const [x2, y2] = pointAt(i, 1)
        const [lx, ly] = pointAt(i, 1.24)
        return (
          <g key={d.key}>
            <line x1={cx} y1={cy} x2={x2} y2={y2} stroke="currentColor" strokeOpacity={0.16} />
            <text
              x={lx}
              y={ly}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize="10"
              fill="currentColor"
              opacity={0.85}
            >
              {d.label}
            </text>
          </g>
        )
      })}
      <polygon
        points={polygonStr}
        fill="var(--accent-color)"
        fillOpacity={0.28}
        stroke="var(--accent-color)"
        strokeWidth={2}
      />
      {dataPts.map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={3} fill="var(--accent-color)" />
      ))}
    </svg>
  )
}
