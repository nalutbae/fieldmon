/**
 * Tab 4 (Digital Twin) — 순수 로직 레이어.
 *
 * three.js import 가 없는 파일로 분리한 이유:
 *  - 상태 → 색상 규칙과 좌표 매핑을 three 렌더러 없이도 단위 테스트/검증할 수 있게 한다.
 *  - 씬(scene) 구현이 바뀌어도 색상 계약은 유지된다.
 */
import type { DataPointValue, Device } from '../../types'

/** 기기 표현 상태. 색상 3단계 + 오프라인은 별도 처리. */
export type TwinStatus = 'normal' | 'warning' | 'critical'

/**
 * 상태 색상 계약 (body 요구사항 그대로).
 *  - normal   : 포인트 알람 없음
 *  - warning  : 포인트 알람 1개
 *  - critical : 알람 2개 이상 또는 활성 데이터 관계에 포함
 */
export const STATUS_HEX: Record<TwinStatus, string> = {
  normal: '#34d399',
  warning: '#f59e0b',
  critical: '#ef4444',
}

/** 씬 팔레트 — 다크 산업 관제 테마(index.css 의 fm-* 토큰)와 맞춘다. */
export const TWIN_PALETTE = {
  background: '#06090f',
  gridMinor: '#111c2c',
  gridMajor: '#1d2f49',
  ground: '#070b12',
  boundary: '#1b2740',
  selection: '#22d3ee',
  offline: '#475569',
  label: '#e2e8f0',
  labelDim: '#94a3b8',
} as const

/** 바닥 격자 크기 (요구사항: 20x20). */
export const FLOOR_SIZE = 20

/**
 * 시뮬레이터 좌표(0~12, 0~8) → 월드 좌표.
 *
 * 백엔드 시드는 x∈[0,12], y∈[0,8] 평면 배치이므로, 20x20 격자(-10~10)의
 * 중앙에 오도록 x-6 / z=y-4 로 평행이동한다. pos_z 는 높이(수직 오프셋)이다.
 * (기기 좌표는 Tab2 매퍼에서 편집 가능하며, 이 매핑은 순수 평행이동이라
 *  좌표가 바뀌어도 메시를 재생성할 필요가 없다.)
 */
export function deviceWorldPosition(device: Pick<Device, 'pos_x' | 'pos_y' | 'pos_z'>): {
  x: number
  y: number
  z: number
} {
  return {
    x: device.pos_x - 6,
    // y 는 바닥 기준 높이 — 메시 내부에서 박스 높이의 절반만큼 띄운다.
    y: device.pos_z,
    z: device.pos_y - 4,
  }
}

/**
 * 상태 판정.
 * 관계 활성은 "데이터가 실제로 흐르는 중"이라는 뜻이므로 알람 1개보다 강하게 취급한다.
 */
export function resolveStatus(alarms: number, inActiveRelation: boolean): TwinStatus {
  if (inActiveRelation || alarms >= 2) return 'critical'
  if (alarms >= 1) return 'warning'
  return 'normal'
}

/** 관계 캐시 키 — 관계 id 만으로는 색/끝점 변경을 놓칠 수 있어 함께 담는다. */
export function relationKey(rel: {
  id: number
  color: string
  source_device_id: number | null
  target_device_id: number | null
}): string {
  return `${rel.id}:${rel.source_device_id ?? 'x'}>${rel.target_device_id ?? 'x'}:${rel.color}`
}

export interface DeviceLabel {
  /** 기기명 */
  title: string
  /** 보조 줄 — 대표 측정값 (없으면 설명) */
  detail: string
  /** 알람 개수 */
  alarms: number
}

/** 스프라이트 라벨에 표시할 2줄 텍스트. 값이 바뀌면 문자열이 바뀐다. */
export function deviceLabel(device: Device, values?: DataPointValue[]): DeviceLabel {
  const list = values ?? device.values
  const first = list.find((v) => v.value != null && Number.isFinite(v.value))
  let detail = device.description || '—'
  if (first) {
    const decimals = Math.abs(first.value) < 10 ? 2 : 1
    detail = `${first.name} ${first.value.toFixed(decimals)}${first.unit ? ` ${first.unit}` : ''}`
  }
  const alarms = list.reduce((n, v) => n + (v.alarm ? 1 : 0), 0)
  return { title: device.name, detail, alarms }
}

/** min/max 대비 현재값 위치(0~1). 임계값이 없으면 null. */
export function alarmRangePosition(value: number, min: number | null, max: number | null): number | null {
  if (!Number.isFinite(value)) return null
  if (min == null || max == null || max === min) return null
  const t = (value - min) / (max - min)
  return Math.max(0, Math.min(1, t))
}

/** 16진 색 → rgba 문자열 (HTML 오버레이/범례에서 사용). */
export function hexToRgba(hex: string, alpha: number): string {
  const normalized = hex.replace('#', '')
  const full =
    normalized.length === 3
      ? normalized
          .split('')
          .map((c) => c + c)
          .join('')
      : normalized
  const int = Number.parseInt(full, 16)
  if (!Number.isFinite(int)) return `rgba(148, 163, 184, ${alpha})`
  const r = (int >> 16) & 255
  const g = (int >> 8) & 255
  const b = int & 255
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}
