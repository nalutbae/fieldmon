import { useMemo } from 'react'
import type { TagHistoryPoint } from '../../types'

/**
 * 태그 트렌드 차트 — 순수 SVG (외부 차트 라이브러리 없음).
 *
 * SCADA 관제 화면 관례대로:
 * - 값이 높은 쪽이 위 (Y축 상단이 최대)
 * - 경고/경보 임계선을 점선으로 겹쳐 그린다 → 값이 어디를 넘었는지 한눈에 보임
 * - 마지막 점에 마커를 두고 현재값을 강조한다
 */
export function TrendChart({
  points,
  warnHigh,
  warnLow,
  alarmHigh,
  alarmLow,
  color = '#22d3ee',
  height = 160,
}: {
  points: TagHistoryPoint[]
  warnHigh?: number | null
  warnLow?: number | null
  alarmHigh?: number | null
  alarmLow?: number | null
  color?: string
  height?: number
}) {
  const W = 600
  const H = height
  const PAD_L = 46
  const PAD_R = 10
  const PAD_T = 10
  const PAD_B = 20

  const geom = useMemo(() => {
    const valid = points.filter((p) => p.value != null && Number.isFinite(p.value))
    if (valid.length === 0) return null

    const values = valid.map((p) => p.value as number)
    const thresholds = [warnHigh, warnLow, alarmHigh, alarmLow].filter(
      (t): t is number => t != null && Number.isFinite(t),
    )
    let min = Math.min(...values, ...thresholds)
    let max = Math.max(...values, ...thresholds)
    // 값이 하나뿐일 때 (또는 전부 같은 값일 때) 0으로 나누는 것을 피한다.
    if (max === min) {
      max += 1
      min -= 1
    }
    const span = max - min
    min -= span * 0.1
    max += span * 0.1

    const innerW = W - PAD_L - PAD_R
    const innerH = H - PAD_T - PAD_B

    // X축은 "인덱스" 기준 — 타임스탬프 간격이 불규칙해도 선이 화면을 꽉 채운다.
    const x = (i: number) => PAD_L + (valid.length === 1 ? innerW / 2 : (i / (valid.length - 1)) * innerW)
    const y = (v: number) => PAD_T + innerH - ((v - min) / (max - min)) * innerH

    const line = valid.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(2)},${y(p.value as number).toFixed(2)}`).join(' ')
    const area = `${line} L${x(valid.length - 1).toFixed(2)},${(PAD_T + innerH).toFixed(2)} L${x(0).toFixed(2)},${(PAD_T + innerH).toFixed(2)} Z`

    return { valid, x, y, line, area, min, max, innerW, innerH, lastIndex: valid.length - 1 }
  }, [points, warnHigh, warnLow, alarmHigh, alarmLow])

  if (!geom) {
    return (
      <div
        className="flex items-center justify-center rounded border border-dashed border-fm-line text-[11px] text-slate-600"
        style={{ height: H }}
      >
        이력 데이터가 없습니다
      </div>
    )
  }

  const { valid, x, y, line, area, min, max, lastIndex } = geom
  const last = valid[lastIndex]

  /** 임계선을 그리는 헬퍼 — 값이 있으면 점선 + 라벨. */
  const thresholdLine = (value: number | null | undefined, stroke: string, label: string) => {
    if (value == null || !Number.isFinite(value)) return null
    // 범위 밖 임계선은 선을 그리지 않는다 (축을 깨뜨림).
    if (value < min || value > max) return null
    const py = y(value)
    return (
      <g key={label}>
        <line
          x1={PAD_L}
          x2={W - PAD_R}
          y1={py}
          y2={py}
          stroke={stroke}
          strokeWidth={1}
          strokeDasharray="4 4"
          opacity={0.75}
        />
        <text x={W - PAD_R} y={py - 3} textAnchor="end" fontSize={8} fill={stroke} opacity={0.9}>
          {label}
        </text>
      </g>
    )
  }

  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ height: H }} role="img"
        aria-label={`태그 트렌드 차트 — ${valid.length}개 포인트`}>
        {/* 그리드 (4칸) */}
        {[0, 1, 2, 3].map((i) => {
          const gy = PAD_T + (geom.innerH / 3) * i
          const gv = max - ((max - min) / 3) * i
          return (
            <g key={i}>
              <line x1={PAD_L} x2={W - PAD_R} y1={gy} y2={gy} stroke="#1b2740" strokeWidth={1} opacity={0.6} />
              <text x={PAD_L - 6} y={gy + 3} textAnchor="end" fontSize={8} fill="#475569" className="font-mono">
                {Number(gv.toFixed(2))}
              </text>
            </g>
          )
        })}

        {/* 임계선 */}
        {thresholdLine(alarmHigh, '#ef4444', '경보 상한')}
        {thresholdLine(warnHigh, '#f59e0b', '경고 상한')}
        {thresholdLine(warnLow, '#f59e0b', '경고 하한')}
        {thresholdLine(alarmLow, '#ef4444', '경보 하한')}

        {/* 영역 + 선 */}
        <path d={area} fill={color} opacity={0.1} />
        <path d={line} fill="none" stroke={color} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />

        {/* 마지막 점 (현재값) */}
        <circle cx={x(lastIndex)} cy={y(last.value as number)} r={3} fill={color} />
        <circle cx={x(lastIndex)} cy={y(last.value as number)} r={6} fill={color} opacity={0.25} />

        {/* 시작/끝 시각 */}
        <text x={PAD_L} y={H - 5} fontSize={8} fill="#475569" className="font-mono">
          {formatTime(valid[0].ts)}
        </text>
        <text x={W - PAD_R} y={H - 5} textAnchor="end" fontSize={8} fill="#475569" className="font-mono">
          {formatTime(last.ts)}
        </text>
      </svg>
    </div>
  )
}

/** "2026-11-21 19:08:36.229" → "19:08:36". */
function formatTime(ts: string): string {
  const m = /(\d{2}):(\d{2}):(\d{2})/.exec(ts)
  return m ? `${m[1]}:${m[2]}:${m[3]}` : ts
}
