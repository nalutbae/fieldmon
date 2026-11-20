import { ArrowRight, Pencil, Trash2, Zap } from 'lucide-react'
import type { DataPointRecord, DeviceRecord, RelationRecord } from '../../types'
import { describeRelation, formatNumber, resolvePoint } from '../../lib/relations'

/**
 * 관계 카드 목록 (Tab3).
 *
 * 실시간 하이라이트 규칙:
 *  - WS 스냅샷의 `active_relations` 에 들어 있는 관계 = 조건이 지금 성립 → ACTIVE 배지
 *  - 그중 소스 포인트가 **현재 경보 상태**인 관계는 빨강 (위험) / 아니면 초록 (정상 가동)
 *  - 비활성 관계는 회색 (대기)
 *
 * 빨강/초록을 구분하는 기준이 있어야 색이 의미를 갖는다 — 그래서 "활성" 여부만으로는
 * 부족하고 "활성이면서 소스가 경보 중인지"를 함께 본다.
 */
export function RelationList({
  relations,
  devices,
  points,
  activeRelationIds,
  sourceAlarms,
  sourceValues,
  onEdit,
  onDelete,
}: {
  relations: RelationRecord[]
  devices: DeviceRecord[]
  points: DataPointRecord[]
  /** WS 스냅샷 active_relations 의 id 집합 */
  activeRelationIds: Set<number>
  /** 포인트 id → 현재 경보 상태 ('high'|'low'|null) */
  sourceAlarms: Map<number, string | null>
  /** 포인트 id → 현재 값 */
  sourceValues: Map<number, number>
  onEdit: (relation: RelationRecord) => void
  onDelete: (relation: RelationRecord) => void
}) {
  if (relations.length === 0) {
    return (
      <div className="flex flex-1 items-center justify-center py-16 text-center text-[12px] text-slate-600">
        등록된 데이터 관계가 없습니다 — 새 관계를 추가해 데이터 흐름을 정의하세요
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-2">
      {relations.map((rel) => {
        const active = activeRelationIds.has(rel.id)
        const src = resolvePoint(rel.source_point_id, devices, points)
        const tgt = resolvePoint(rel.target_point_id, devices, points)
        const alarm = sourceAlarms.get(rel.source_point_id) ?? null
        const value = sourceValues.get(rel.source_point_id)

        // 활성 + 소스 경보 → 빨강 / 활성 + 정상 → 초록 / 비활성 → 회색
        const tone = !active
          ? {
              ring: 'border-fm-line',
              bg: 'bg-fm-panel',
              text: 'text-slate-300',
              chip: 'bg-slate-700/60 text-slate-300',
              badge: null,
            }
          : alarm
            ? {
                ring: 'border-red-500/70 bg-red-500/5',
                bg: 'bg-red-500/5',
                text: 'text-red-200',
                chip: 'bg-red-500/20 text-red-200',
                badge: 'border-red-500/70 bg-red-500/15 text-red-300',
              }
            : {
                ring: 'border-emerald-500/60 bg-emerald-500/5',
                bg: 'bg-emerald-500/5',
                text: 'text-emerald-200',
                chip: 'bg-emerald-500/20 text-emerald-200',
                badge: 'border-emerald-500/70 bg-emerald-500/15 text-emerald-300',
              }

        return (
          <article
            key={rel.id}
            className={`fm-panel border p-3 transition-colors ${tone.ring}`}
            data-relation-id={rel.id}
            data-active={active ? 'true' : 'false'}
          >
            <div className="flex items-start justify-between gap-3">
              {/* 요약 */}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  {active ? (
                    <span
                      className={`flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[9px] font-bold tracking-wider ${tone.badge}`}
                    >
                      <Zap size={9} />
                      ACTIVE
                    </span>
                  ) : (
                    <span className="rounded border border-fm-line px-1.5 py-0.5 font-mono text-[9px] tracking-wider text-slate-600">
                      IDLE
                    </span>
                  )}
                  {alarm ? (
                    <span className="rounded border border-red-900/70 bg-red-500/10 px-1.5 py-0.5 font-mono text-[9px] text-red-300">
                      소스 경보 {alarm === 'high' ? 'HIGH' : 'LOW'}
                    </span>
                  ) : null}
                  <span className="font-mono text-[10px] text-slate-600">#{rel.id}</span>
                  {rel.description ? (
                    <span className="truncate text-[11px] text-slate-500">{rel.description}</span>
                  ) : null}
                </div>

                {/* 흐름: 소스 → 조건 → 대상 */}
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <FlowChip
                    label={`${src.device} · ${src.point}`}
                    value={value}
                    unit={src.unit}
                    active={active}
                    alarm={alarm}
                    color={rel.color}
                  />

                  <span className="flex items-center gap-1 font-mono text-[12px] font-semibold text-slate-300">
                    {rel.condition_op}
                    <span className="text-amber-300">{formatNumber(rel.threshold)}</span>
                    <ArrowRight size={13} className="text-slate-500" />
                  </span>

                  <FlowChip
                    label={`${tgt.device} · ${tgt.point}`}
                    value={sourceValues.get(rel.target_point_id)}
                    unit={tgt.unit}
                    active={active}
                    alarm={null}
                    color={rel.color}
                  />
                </div>

                {/* 조건 요약 문자열 */}
                <p className="mt-1.5 font-mono text-[10px] text-slate-600">
                  {describeRelation(rel, devices, points)}
                </p>
              </div>

              {/* 색상 + 액션 */}
              <div className="flex shrink-0 items-center gap-2">
                <span
                  className="h-6 w-1.5 rounded-full"
                  style={{ backgroundColor: rel.color }}
                  title={`관계 색상 ${rel.color}`}
                />
                <span className="flex items-center gap-0.5">
                  <button
                    type="button"
                    onClick={() => onEdit(rel)}
                    title="관계 수정"
                    className="rounded p-1 text-slate-500 transition-colors hover:bg-slate-800 hover:text-cyan-300"
                  >
                    <Pencil size={12} />
                  </button>
                  <button
                    type="button"
                    onClick={() => onDelete(rel)}
                    title="관계 삭제"
                    className="rounded p-1 text-slate-500 transition-colors hover:bg-slate-800 hover:text-red-300"
                  >
                    <Trash2 size={12} />
                  </button>
                </span>
              </div>
            </div>
          </article>
        )
      })}
    </div>
  )
}

/** 흐름 노드 — 기기·포인트 라벨과 현재 값. */
function FlowChip({
  label,
  value,
  unit,
  active,
  alarm,
  color,
}: {
  label: string
  value: number | undefined
  unit: string
  active: boolean
  alarm: string | null
  color: string
}) {
  return (
    <span
      className={`flex min-w-0 items-center gap-1.5 rounded border px-2 py-1 ${
        active ? 'border-fm-line bg-fm-panel-2' : 'border-fm-line-soft bg-fm-panel/60'
      }`}
    >
      <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: color }} />
      <span className="truncate text-[11px] text-slate-300">{label}</span>
      {value != null && Number.isFinite(value) ? (
        <span
          className={`shrink-0 font-mono text-[11px] ${alarm ? 'font-semibold text-red-400' : 'text-slate-400'}`}
        >
          {Number.isInteger(value) ? value : value.toFixed(2)}
          {unit ? <span className="ml-0.5 text-slate-600">{unit}</span> : null}
        </span>
      ) : (
        <span className="shrink-0 font-mono text-[10px] text-slate-600">—</span>
      )}
    </span>
  )
}
