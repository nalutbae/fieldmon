import { AlertTriangle, Pencil, Plus, Table2, Trash2 } from 'lucide-react'
import type { DataPointRecord, DataPointValue } from '../../types'
import { DATA_TYPE_BYTES } from '../../types'

/**
 * 데이터 포인트 테이블 (Tab2 우측).
 *
 * byte_index 는 페이로드 기준 오프셋이고, 데이터 타입이 정하면 바이트 길이가
 * 결정된다 — 두 값을 함께 보여줘야 매핑이 왜 틀렸는지 눈으로 확인된다.
 */
export function DataPointTable({
  deviceName,
  points,
  liveValues,
  onAdd,
  onEdit,
  onDelete,
}: {
  deviceName: string | null
  points: DataPointRecord[]
  /** 포인트 id → 실시간 측정값 (WS 스냅샷) */
  liveValues: Map<number, DataPointValue>
  onAdd: () => void
  onEdit: (point: DataPointRecord) => void
  onDelete: (point: DataPointRecord) => void
}) {
  return (
    <section className="fm-panel flex min-h-0 flex-col">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <Table2 size={13} className="text-cyan-400" />
          데이터 포인트
          {deviceName ? (
            <span className="font-mono text-[10px] normal-case text-slate-500">· {deviceName}</span>
          ) : null}
          <span className="font-mono text-[10px] text-slate-600">({points.length})</span>
        </h2>
        <button
          type="button"
          onClick={onAdd}
          disabled={deviceName == null}
          className="flex items-center gap-1 rounded border border-cyan-600/60 bg-cyan-500/10 px-2 py-1 text-[11px] text-cyan-300 transition-colors hover:bg-cyan-500/20 disabled:cursor-not-allowed disabled:opacity-40"
          title={deviceName == null ? '먼저 기기를 선택하세요' : '데이터 포인트 추가'}
        >
          <Plus size={11} />
          포인트 추가
        </button>
      </div>

      <div className="fm-scroll min-h-0 flex-1 overflow-auto">
        {deviceName == null ? (
          <div className="py-10 text-center text-[11px] text-slate-600">
            좌측에서 기기를 선택하면 포인트 테이블이 표시됩니다
          </div>
        ) : points.length === 0 ? (
          <div className="py-10 text-center text-[11px] text-slate-600">
            이 기기에 등록된 포인트가 없습니다 — 바이트 테스터로 추가할 수 있습니다
          </div>
        ) : (
          <table className="w-full border-collapse text-left">
            <thead className="sticky top-0 z-10 bg-fm-panel-2">
              <tr className="fm-label">
                <th className="px-2.5 py-1.5 font-semibold">이름</th>
                <th className="px-2 py-1.5 font-semibold">Byte</th>
                <th className="px-2 py-1.5 font-semibold">Len</th>
                <th className="px-2 py-1.5 font-semibold">Type</th>
                <th className="px-2 py-1.5 font-semibold">Scale</th>
                <th className="px-2 py-1.5 font-semibold">단위</th>
                <th className="px-2 py-1.5 font-semibold">알람 하한</th>
                <th className="px-2 py-1.5 font-semibold">알람 상한</th>
                <th className="px-2 py-1.5 font-semibold">현재값</th>
                <th className="px-2 py-1.5 font-semibold">
                  <span className="sr-only">작업</span>
                </th>
              </tr>
            </thead>
            <tbody className="font-mono text-[11px]">
              {points.map((p) => {
                const live = liveValues.get(p.id)
                const natural = DATA_TYPE_BYTES[p.data_type]
                const lenMismatch = natural != null && natural !== p.byte_length
                return (
                  <tr key={p.id} className="border-t border-fm-line-soft/70 hover:bg-fm-panel-2/50">
                    <td className="px-2.5 py-1.5 font-sans font-medium text-slate-200">{p.name}</td>
                    <td className="px-2 py-1.5 text-cyan-300/90">{p.byte_index}</td>
                    <td
                      className={`px-2 py-1.5 ${lenMismatch ? 'text-red-400' : 'text-slate-400'}`}
                      title={lenMismatch ? `${p.data_type} 의 길이는 ${natural} 바이트여야 합니다` : undefined}
                    >
                      {p.byte_length}
                    </td>
                    <td className="px-2 py-1.5 text-slate-300">
                      {p.data_type}
                      {(natural ?? 1) > 1 ? (
                        <span className="ml-1 text-[9px] text-slate-500" title="바이트 순서">
                          {p.byte_order}
                        </span>
                      ) : null}
                      {p.bit_index != null ? (
                        <span className="ml-1 rounded bg-cyan-500/10 px-1 text-[9px] text-cyan-300" title="비트 추출">
                          bit {p.bit_index}
                        </span>
                      ) : null}
                    </td>
                    <td className="px-2 py-1.5 text-slate-400">{p.scale}</td>
                    <td className="px-2 py-1.5 text-slate-500">{p.unit || '—'}</td>
                    <td className="px-2 py-1.5 text-slate-500">
                      {p.alarm_min == null ? '—' : p.alarm_min}
                    </td>
                    <td className="px-2 py-1.5 text-slate-500">
                      {p.alarm_max == null ? '—' : p.alarm_max}
                    </td>
                    <td className="px-2 py-1.5">
                      <span
                        className={`flex items-center gap-1 ${
                          live?.alarm ? 'font-semibold text-red-400' : 'text-slate-300'
                        }`}
                      >
                        {live?.alarm ? <AlertTriangle size={10} className="shrink-0" /> : null}
                        {live ? formatLive(live.value, live.unit) : '—'}
                      </span>
                    </td>
                    <td className="px-2 py-1.5">
                      <span className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => onEdit(p)}
                          title="포인트 수정"
                          className="rounded p-1 text-slate-500 transition-colors hover:bg-slate-800 hover:text-cyan-300"
                        >
                          <Pencil size={11} />
                        </button>
                        <button
                          type="button"
                          onClick={() => onDelete(p)}
                          title="포인트 삭제"
                          className="rounded p-1 text-slate-500 transition-colors hover:bg-slate-800 hover:text-red-300"
                        >
                          <Trash2 size={11} />
                        </button>
                      </span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  )
}

function formatLive(value: number, unit: string): string {
  if (!Number.isFinite(value)) return '—'
  const n = Math.abs(value) >= 100 ? value.toFixed(1) : value.toFixed(2)
  return unit ? `${n} ${unit}` : n
}
