import type { DataPointRecord, DeviceRecord, RelationRecord } from '../types'

/**
 * 관계 요약 문자열 생성 (Tab3 미리보기용).
 *
 * 예: "사출성형 펌프 A · 베어링 온도 > 75 → 냉각팬 1호기 · 팬 RPM"
 *
 * 백엔드가 `description` 을 별도 필드로 갖고 있으므로, 요약 문자열은
 * 설명과 분리해 "조건" 만 구조적으로 표현한다.
 */
export function describeRelation(
  rel: RelationRecord,
  devices: DeviceRecord[],
  points: DataPointRecord[],
): string {
  const src = resolvePoint(rel.source_point_id, devices, points)
  const tgt = resolvePoint(rel.target_point_id, devices, points)
  return `${src.device} · ${src.point} ${rel.condition_op} ${formatNumber(rel.threshold)} → ${tgt.device} · ${tgt.point}`
}

/** "1 사출성형 펌프 A 베어링온도" 형태의 라벨 (드롭다운/툴팁용). */
export function pointLabel(
  pointId: number | null | undefined,
  devices: DeviceRecord[],
  points: DataPointRecord[],
): string {
  const r = resolvePoint(pointId, devices, points)
  return `${r.device} ${r.point}`
}

export interface ResolvedPoint {
  device: string
  point: string
  deviceId: number | null
  pointRecord: DataPointRecord | null
  unit: string
}

export function resolvePoint(
  pointId: number | null | undefined,
  devices: DeviceRecord[],
  points: DataPointRecord[],
): ResolvedPoint {
  const pt = points.find((p) => p.id === pointId)
  if (!pt) {
    return { device: '알 수 없음', point: '—', deviceId: null, pointRecord: null, unit: '' }
  }
  const dev = devices.find((d) => d.id === pt.device_id)
  return {
    device: dev?.name ?? `기기#${pt.device_id}`,
    point: pt.name,
    deviceId: pt.device_id,
    pointRecord: pt,
    unit: pt.unit ?? '',
  }
}

/** 숫자를 깔끔하게 (75.0 → "75", 9.25 → "9.25"). */
export function formatNumber(n: number): string {
  if (!Number.isFinite(n)) return '—'
  return Number.isInteger(n) ? String(n) : String(Number(n.toFixed(4)))
}
