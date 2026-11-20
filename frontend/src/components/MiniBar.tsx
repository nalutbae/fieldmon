import type { DataPointValue } from '../types'

/**
 * 미니 게이지 바.
 * alarm_min/alarm_max 를 정규화 구간으로 삼아 현재값의 위치를 0~100%로 매긴다.
 * 경계가 없는 점은 0~max_abs 기준으로 방정식을 세운다.
 */
export function MiniBar({ value }: { value: DataPointValue }) {
  const { min, max, alarm, value: v } = value

  let pct = 50
  let tone = 'bg-cyan-400/80'

  if (max != null && min != null && max > min) {
    pct = ((v - min) / (max - min)) * 100
  } else if (max != null && max !== 0) {
    pct = (v / max) * 100
  } else if (min != null && min !== 0) {
    pct = (v / min) * 100
  }

  pct = Math.max(0, Math.min(100, pct))

  if (alarm) {
    tone = 'bg-red-500'
  } else if (max != null && v >= max * 0.9) {
    tone = 'bg-amber-400'
  } else if (min != null && v <= min * 1.1) {
    tone = 'bg-amber-400'
  }

  return (
    <div className="fm-track" role="presentation">
      <div
        className={`h-full rounded-full transition-[width] duration-300 ease-out ${tone}`}
        style={{ width: `${pct}%` }}
      />
    </div>
  )
}
