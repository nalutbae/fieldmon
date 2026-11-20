import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, GitBranch, Plus, RefreshCw } from 'lucide-react'
import type { RelationRecord } from '../types'
import { deleteRelation } from '../store'
import { useFieldMon } from '../store'
import { useMapper } from '../mapperStore'
import { RelationList } from '../components/relations/RelationList'
import { RelationFormModal } from '../components/relations/RelationFormModal'

/**
 * Tab 3 — Data Correlation & Flow Builder.
 *
 * 관계 CRUD (기기.포인트 드롭다운) + WS 스냅샷 `active_relations` 기반 실시간 하이라이트.
 */
export function RelationsTab() {
  const { devices, points, relations, loading, loadError, refresh } = useMapper()
  const activeRelations = useFieldMon((s) => s.activeRelations)
  const liveDevices = useFieldMon((s) => s.devices)

  const [modal, setModal] = useState<{ open: boolean; relation: RelationRecord | null }>({
    open: false,
    relation: null,
  })
  const [confirm, setConfirm] = useState<{ id: number; label: string } | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void refresh()
  }, [refresh])

  const activeRelationIds = useMemo(() => {
    const s = new Set<number>()
    for (const r of activeRelations) s.add(r.id)
    return s
  }, [activeRelations])

  /** 포인트 id → 현재 값 / 경보 상태 (WS 스냅샷 실측값 기준). */
  const { sourceValues, sourceAlarms } = useMemo(() => {
    const values = new Map<number, number>()
    const alarms = new Map<number, string | null>()
    for (const d of liveDevices) {
      for (const v of d.values) {
        values.set(v.point_id, v.value)
        alarms.set(v.point_id, v.alarm)
      }
    }
    return { sourceValues: values, sourceAlarms: alarms }
  }, [liveDevices])

  const handleSaved = useCallback(() => {
    setActionError(null)
    void refresh()
  }, [refresh])

  const runDelete = useCallback(async () => {
    if (!confirm) return
    setBusy(true)
    setActionError(null)
    try {
      await deleteRelation(confirm.id)
      setConfirm(null)
      await refresh()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err))
      setConfirm(null)
    } finally {
      setBusy(false)
    }
  }, [confirm, refresh])

  const activeCount = relations.filter((r) => activeRelationIds.has(r.id)).length

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-3">
      {/* 상단 바 */}
      <div className="fm-panel flex flex-wrap items-center justify-between gap-3 px-3 py-2">
        <div className="flex items-center gap-3">
          <h1 className="text-sm font-semibold text-slate-100">Data Correlation &amp; Flow Builder</h1>
          <span className="text-[11px] text-slate-500">
            관계 {relations.length}개 ·{' '}
            <span className={activeCount > 0 ? 'text-emerald-300' : 'text-slate-500'}>활성 {activeCount}개</span>
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => void refresh()}
            disabled={loading}
            className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
          >
            <RefreshCw size={11} className={loading ? 'animate-spin' : ''} />
            새로고침
          </button>
          <button
            type="button"
            onClick={() => setModal({ open: true, relation: null })}
            className="flex items-center gap-1 rounded border border-cyan-600/60 bg-cyan-500/10 px-2 py-1 text-[11px] text-cyan-300 transition-colors hover:bg-cyan-500/20"
          >
            <Plus size={11} />
            관계 추가
          </button>
        </div>
      </div>

      {(loadError || actionError) && (
        <div className="flex items-center gap-1.5 rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
          <AlertTriangle size={12} />
          {loadError ?? actionError}
        </div>
      )}

      {/* 범례 */}
      <div className="flex flex-wrap items-center gap-3 rounded border border-fm-line bg-fm-panel/60 px-3 py-1.5 text-[10px] text-slate-500">
        <span className="fm-label">범례</span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm border border-emerald-500/70 bg-emerald-500/15" />
          활성 · 소스 정상
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm border border-red-500/70 bg-red-500/15" />
          활성 · 소스 경보
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm border border-fm-line bg-fm-panel" />
          대기
        </span>
        <span className="ml-auto text-slate-600">
          활성 표시는 WS 스냅샷의 active_relations 기준 · 0.3초마다 갱신
        </span>
      </div>

      {/* 관계 목록 */}
      <div className="fm-scroll min-h-0 flex-1 overflow-y-auto">
        {devices.length === 0 && points.length === 0 && !loading ? (
          <div className="flex flex-col items-center gap-2 py-16 text-slate-600">
            <GitBranch size={22} />
            <span className="text-[12px]">먼저 Tab2에서 기기와 포인트를 등록하세요</span>
          </div>
        ) : (
          <RelationList
            relations={relations}
            devices={devices}
            points={points}
            activeRelationIds={activeRelationIds}
            sourceAlarms={sourceAlarms}
            sourceValues={sourceValues}
            onEdit={(relation) => setModal({ open: true, relation })}
            onDelete={(relation) =>
              setConfirm({ id: relation.id, label: relation.description || `관계 #${relation.id}` })
            }
          />
        )}
      </div>

      {/* 모달 */}
      <RelationFormModal
        open={modal.open}
        relation={modal.relation}
        devices={devices}
        points={points}
        onClose={() => setModal({ open: false, relation: null })}
        onSaved={handleSaved}
      />

      {/* 삭제 확인 */}
      {confirm ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          onClick={() => setConfirm(null)}
          role="presentation"
        >
          <div
            className="fm-panel w-full max-w-sm p-4 shadow-2xl shadow-black/60"
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
          >
            <h2 className="text-sm font-semibold text-slate-100">관계 삭제</h2>
            <p className="mt-1.5 text-[12px] text-slate-400">
              <span className="font-medium text-slate-200">{confirm.label}</span> 을(를) 삭제합니다.
            </p>
            <div className="mt-3 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirm(null)}
                disabled={busy}
                className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 hover:border-slate-600 disabled:opacity-50"
              >
                취소
              </button>
              <button
                type="button"
                onClick={() => void runDelete()}
                disabled={busy}
                className="rounded bg-red-600/80 px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-red-500 disabled:opacity-50"
              >
                {busy ? '삭제 중…' : '삭제'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
