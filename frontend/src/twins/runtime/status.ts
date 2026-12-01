/**
 * 트윈 공통 색·상태 규칙 — 모든 트윈이 같은 색으로 같은 뜻을 보여야 한다 (기기 배치 뷰와 동일).
 *
 *   정상 초록 · 경계 주황(알람 1) · 경보 빨강(알람 2+ 또는 활성 관계) · 오프라인 회색 · 선택 청록
 */
import type { Device, Relation } from '../../types'
import { STATUS_HEX, TWIN_PALETTE } from '../../components/three/twinColors'

export type DeviceState = 'normal' | 'warning' | 'critical' | 'offline'

export const TWIN_COLORS = {
  normal: STATUS_HEX.normal,
  warning: STATUS_HEX.warning,
  critical: STATUS_HEX.critical,
  offline: TWIN_PALETTE.offline,
  selected: TWIN_PALETTE.selection,
  background: TWIN_PALETTE.background,
  ground: TWIN_PALETTE.ground,
  gridMinor: TWIN_PALETTE.gridMinor,
  gridMajor: TWIN_PALETTE.gridMajor,
  /** 흐름·활성 표시 기본색 */
  flow: '#22d3ee',
  /** 정지·비활성 금속 */
  idle: '#64748b',
} as const

/** 기기 상태 — 오프라인이 가장 우선, 그다음 알람 수·활성 관계 */
export function deviceState(device: Device | undefined | null, relations?: readonly Relation[]): DeviceState {
  if (!device || !device.online) return 'offline'
  const inRelation = !!relations?.some((r) => r.source_device_id === device.id || r.target_device_id === device.id)
  if (device.alarms >= 2 || inRelation) return 'critical'
  if (device.alarms === 1) return 'warning'
  return 'normal'
}

export function stateColor(state: DeviceState): string {
  return TWIN_COLORS[state]
}

export const STATE_LABEL: Record<DeviceState, string> = {
  normal: '정상',
  warning: '경계',
  critical: '경보',
  offline: '오프라인',
}

/** 값 → 색 그라데이션 (stops 는 값 오름차순) — 온도·부하 표현 */
export function gradient(value: number, stops: readonly (readonly [number, string])[]): string {
  if (stops.length === 0) return '#ffffff'
  if (value <= stops[0][0]) return stops[0][1]
  const lastStop = stops[stops.length - 1]
  if (value >= lastStop[0]) return lastStop[1]
  for (let i = 1; i < stops.length; i++) {
    const [v1, c1] = stops[i]
    const [v0, c0] = stops[i - 1]
    if (value <= v1) return mixHex(c0, c1, (value - v0) / (v1 - v0))
  }
  return lastStop[1]
}

function mixHex(a: string, b: string, k: number): string {
  const pa = parseInt(a.slice(1), 16)
  const pb = parseInt(b.slice(1), 16)
  const ch = (s: number) => Math.round(((pa >> s) & 255) + (((pb >> s) & 255) - ((pa >> s) & 255)) * k)
  return `#${((ch(16) << 16) | (ch(8) << 8) | ch(0)).toString(16).padStart(6, '0')}`
}

/** 자주 쓰는 그라데이션 */
export const GRADIENTS = {
  /** 온도: 차가움(파랑) → 정상(초록) → 뜨거움(빨강). 값 범위는 바인딩에서 맞춘다 */
  temperature: (lo: number, hi: number) =>
    [
      [lo, '#38bdf8'],
      [lo + (hi - lo) * 0.5, '#34d399'],
      [lo + (hi - lo) * 0.8, '#f59e0b'],
      [hi, '#ef4444'],
    ] as const,
  /** 부하율 0~100% */
  load: [
    [0, '#34d399'],
    [70, '#a3e635'],
    [85, '#f59e0b'],
    [100, '#ef4444'],
  ] as const,
}
