import type { TagAlarm, TagQuality, TagRecord } from '../types'

/**
 * 태그 표시 포맷 헬퍼 (Tab "Tags").
 *
 * 태그의 `precision` 이 지정되면 그 자릿수로, 아니면 2자리로 표시한다.
 * 단위는 백엔드가 준 `unit` 을 그대로 붙인다.
 */
export function formatTagValue(tag: Pick<TagRecord, 'kind' | 'precision' | 'unit'>, value: number | null): string {
  if (value == null || !Number.isFinite(value)) return '—'
  if (tag.kind === 'string') return String(value)
  const precision = tag.precision ?? 2
  const n = Math.abs(value) >= 100 ? Number(value.toFixed(Math.max(1, precision - 1))) : Number(value.toFixed(precision))
  return `${n}${tag.unit ? ` ${tag.unit}` : ''}`
}

/** 알람 상태 → 표시 라벨. */
export const ALARM_LABEL: Record<TagAlarm, string> = {
  normal: '정상',
  warning: '경고',
  alarm: '경보',
}

/** 알람 상태 → 텍스트/배지 색 클래스. */
export const ALARM_TONE: Record<TagAlarm, { text: string; chip: string; dot: string }> = {
  normal: { text: 'text-slate-200', chip: 'border-emerald-500/50 bg-emerald-500/10 text-emerald-300', dot: 'bg-emerald-400' },
  warning: { text: 'text-amber-300', chip: 'border-amber-500/60 bg-amber-500/15 text-amber-300', dot: 'bg-amber-400' },
  alarm: { text: 'text-red-300', chip: 'border-red-500/70 bg-red-500/15 text-red-300', dot: 'bg-red-500' },
}

/** 품질 상태 → 표시 라벨. */
export const QUALITY_LABEL: Record<TagQuality, string> = {
  good: '정상',
  unbound: '미연결',
  bad: '불량',
  stale: '갱신 중단',
}

/** 품질 상태 → 텍스트 색. */
export const QUALITY_TONE: Record<TagQuality, string> = {
  good: 'text-slate-500',
  unbound: 'text-slate-600',
  bad: 'text-red-400',
  stale: 'text-amber-400',
}

/**
 * 임계값 요약 문자열 — "경고 75~85 · 경보 85+" 처럼 읽기 좋게.
 * 설정되지 않은 임계값은 생략한다.
 */
export function describeThresholds(tag: TagRecord): string {
  const parts: string[] = []
  const fmt = (n: number | null) => (n == null ? '' : String(Number(n.toFixed(3))))

  if (tag.warn_low != null || tag.warn_high != null) {
    if (tag.warn_low != null && tag.warn_high != null) parts.push(`경고 ${fmt(tag.warn_low)}~${fmt(tag.warn_high)}`)
    else if (tag.warn_high != null) parts.push(`경고 ≥ ${fmt(tag.warn_high)}`)
    else parts.push(`경고 ≤ ${fmt(tag.warn_low)}`)
  }
  if (tag.alarm_low != null || tag.alarm_high != null) {
    if (tag.alarm_low != null && tag.alarm_high != null) parts.push(`경보 ${fmt(tag.alarm_low)}~${fmt(tag.alarm_high)}`)
    else if (tag.alarm_high != null) parts.push(`경보 ≥ ${fmt(tag.alarm_high)}`)
    else parts.push(`경보 ≤ ${fmt(tag.alarm_low)}`)
  }
  if (parts.length === 0) return '임계값 없음'
  return parts.join(' · ') + (tag.deadband > 0 ? ` (데드밴드 ${tag.deadband})` : '')
}

/** 소스 표기 — "1 사출성형 펌프 A · 베어링 온도" 또는 "수동 입력". */
export function describeSource(tag: TagRecord): string {
  if (tag.source === 'manual') return '수동 입력'
  if (tag.source === 'expression') return '파생(수식)'
  if (!tag.bound) return '미연결'
  const dev = tag.device_name ? `#${tag.device_slave ?? '?'} ${tag.device_name}` : '알 수 없음'
  return `${dev} · ${tag.point_name ?? '—'}`
}
