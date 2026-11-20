import { Boxes, Pencil, Plus, Trash2 } from 'lucide-react'
import type { DeviceRecord } from '../../types'
import { Led } from '../ui'

/**
 * 기기 목록 (Tab2 좌측).
 * 선택 + 추가/수정/삭제 진입점.
 */
export function DeviceList({
  devices,
  selectedId,
  onlineIds,
  pointCounts,
  onSelect,
  onAdd,
  onEdit,
  onDelete,
}: {
  devices: DeviceRecord[]
  selectedId: number | null
  /** 실시간 스냅샷에서 온라인인 기기 id 집합 */
  onlineIds: Set<number>
  /** 기기 id → 포인트 개수 */
  pointCounts: Map<number, number>
  onSelect: (id: number) => void
  onAdd: () => void
  onEdit: (device: DeviceRecord) => void
  onDelete: (device: DeviceRecord) => void
}) {
  return (
    <section className="fm-panel flex min-h-0 flex-col">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <Boxes size={13} className="text-cyan-400" />
          기기 목록
          <span className="font-mono text-[10px] text-slate-600">({devices.length})</span>
        </h2>
        <button
          type="button"
          onClick={onAdd}
          className="flex items-center gap-1 rounded border border-cyan-600/60 bg-cyan-500/10 px-2 py-1 text-[11px] text-cyan-300 transition-colors hover:bg-cyan-500/20"
        >
          <Plus size={11} />
          기기 추가
        </button>
      </div>

      <div className="fm-scroll min-h-0 flex-1 overflow-y-auto">
        {devices.length === 0 ? (
          <div className="py-8 text-center text-[11px] text-slate-600">등록된 기기가 없습니다</div>
        ) : (
          <ul className="divide-y divide-fm-line-soft/60">
            {devices.map((d) => {
              const selected = d.id === selectedId
              const count = pointCounts.get(d.id) ?? 0
              return (
                <li key={d.id}>
                  <div
                    className={`group flex items-center gap-2 px-2.5 py-2 transition-colors ${
                      selected ? 'bg-cyan-500/10' : 'hover:bg-fm-panel-2/70'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelect(d.id)}
                      className="flex min-w-0 flex-1 items-center gap-2 text-left"
                    >
                      <Led
                        tone={onlineIds.has(d.id) ? 'green' : 'slate'}
                        pulse={onlineIds.has(d.id)}
                        title={onlineIds.has(d.id) ? '온라인' : '오프라인'}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-baseline gap-1.5">
                          <span
                            className={`truncate text-[12px] font-medium ${selected ? 'text-cyan-200' : 'text-slate-200'}`}
                          >
                            {d.name}
                          </span>
                          <span className="shrink-0 font-mono text-[10px] text-slate-600">#{d.slave_address}</span>
                        </span>
                        <span className="block truncate text-[10px] text-slate-600">
                          {d.description || '설명 없음'} · 포인트 {count}
                        </span>
                      </span>
                    </button>

                    <span className="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
                      <button
                        type="button"
                        onClick={() => onEdit(d)}
                        title="기기 수정"
                        className="rounded p-1 text-slate-500 transition-colors hover:bg-slate-800 hover:text-cyan-300"
                      >
                        <Pencil size={11} />
                      </button>
                      <button
                        type="button"
                        onClick={() => onDelete(d)}
                        title="기기 삭제"
                        className="rounded p-1 text-slate-500 transition-colors hover:bg-slate-800 hover:text-red-300"
                      >
                        <Trash2 size={11} />
                      </button>
                    </span>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </section>
  )
}
