import type { DataPointValue, Device } from '../types'

/**
 * WS 스냅샷의 기기 목록 → 포인트 id → 최신 측정값 맵.
 *
 * Tab2(포인트 테이블)의 "현재값" 열과 Tab3(관계)의 실시간 상태 표시가 함께 쓴다.
 */
export function buildLiveValueMap(devices: Device[]): Map<number, DataPointValue> {
  const map = new Map<number, DataPointValue>()
  for (const d of devices) {
    for (const v of d.values) map.set(v.point_id, v)
  }
  return map
}

/** 측정값을 사람이 읽기 좋게 (알람 시 빨강 표시용 tone 반환). */
export function liveValueText(v: DataPointValue | undefined): string {
  if (!v) return '—'
  if (!Number.isFinite(v.value)) return '—'
  const n = Math.abs(v.value) >= 100 ? v.value.toFixed(1) : v.value.toFixed(2)
  return v.unit ? `${n} ${v.unit}` : n
}
