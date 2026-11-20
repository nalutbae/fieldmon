import type { DataPointValue } from '../types'

/**
 * 측정값 포맷 — 단위 붙이고 자릿수 정리.
 * |v| >= 100 이면 소수 1자리, 아니면 소수 2자리.
 */
export function formatValue(value: DataPointValue): string {
  const n = Number.isFinite(value.value) ? value.value : 0
  const rounded = Math.abs(n) >= 100 ? n.toFixed(1) : n.toFixed(2)
  return value.unit ? `${rounded} ${value.unit}` : rounded
}
