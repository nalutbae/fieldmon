import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'
import type { DataPointRecord, DeviceRecord } from '../types'
import { deleteDataPoint, deleteDevice } from '../store'
import { useFieldMon } from '../store'
import { useMapper } from '../mapperStore'
import { buildLiveValueMap } from '../lib/live'
import { DeviceList } from '../components/mapper/DeviceList'
import { DataPointTable } from '../components/mapper/DataPointTable'
import { DeviceFormModal } from '../components/mapper/DeviceFormModal'
import { DataPointFormModal } from '../components/mapper/DataPointFormModal'
import type { PointPrefill } from '../components/mapper/DataPointFormModal'
import { ByteTester } from '../components/mapper/ByteTester'

/**
 * Tab 2 — Device & Data Mapper.
 *
 * 좌측: 기기 목록 + CRUD (슬레이브 주소 1~247, 3D 좌표, mesh_id)
 * 우측: 선택 기기의 데이터 포인트 테이블 + CRUD
 * 하단: 바이트 테스터 (최근 raw hex 시각화 → 바이트 클릭 → 포인트 폼 프리필)
 */
export function DevicesTab() {
  const { devices, points, loading, loadError, refresh, loadLogs } = useMapper()
  const selectedDeviceId = useFieldMon((s) => s.selectedDeviceId)
  const selectDevice = useFieldMon((s) => s.selectDevice)
  const liveDevices = useFieldMon((s) => s.devices)

  const [deviceModal, setDeviceModal] = useState<{ open: boolean; device: DeviceRecord | null }>({
    open: false,
    device: null,
  })
  const [pointModal, setPointModal] = useState<{
    open: boolean
    point: DataPointRecord | null
    prefill: PointPrefill | null
  }>({ open: false, point: null, prefill: null })
  const [confirm, setConfirm] = useState<{ kind: 'device' | 'point'; id: number; label: string } | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  // 최초 로드 — 기기/포인트 목록 + 바이트 테스터용 최근 로그
  useEffect(() => {
    void refresh()
    void loadLogs()
  }, [refresh, loadLogs])

  // 선택된 기기가 없으면 첫 번째 기기를 자동 선택 (빈 화면 방지)
  useEffect(() => {
    if (selectedDeviceId == null && devices.length > 0) {
      selectDevice(devices[0].id)
    }
    // 선택된 기기가 삭제돼 사라진 경우 → 남아있는 기기로 되돌린다
    if (selectedDeviceId != null && devices.length > 0 && !devices.some((d) => d.id === selectedDeviceId)) {
      selectDevice(devices[0].id)
    }
  }, [devices, selectedDeviceId, selectDevice])

  const selectedDevice = useMemo(
    () => devices.find((d) => d.id === selectedDeviceId) ?? null,
    [devices, selectedDeviceId],
  )

  const devicePoints = useMemo(
    () => (selectedDeviceId == null ? [] : points.filter((p) => p.device_id === selectedDeviceId)),
    [points, selectedDeviceId],
  )

  const liveValues = useMemo(() => buildLiveValueMap(liveDevices), [liveDevices])

  const onlineIds = useMemo(() => {
    const s = new Set<number>()
    for (const d of liveDevices) if (d.online) s.add(d.id)
    return s
  }, [liveDevices])

  const pointCounts = useMemo(() => {
    const m = new Map<number, number>()
    for (const p of points) m.set(p.device_id, (m.get(p.device_id) ?? 0) + 1)
    return m
  }, [points])

  const handleSaved = useCallback(() => {
    setActionError(null)
    void refresh()
  }, [refresh])

  const runDelete = useCallback(async () => {
    if (!confirm) return
    setBusy(true)
    setActionError(null)
    try {
      if (confirm.kind === 'device') {
        await deleteDevice(confirm.id)
        if (selectedDeviceId === confirm.id) selectDevice(null)
      } else {
        await deleteDataPoint(confirm.id)
      }
      setConfirm(null)
      await refresh()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err))
      setConfirm(null)
    } finally {
      setBusy(false)
    }
  }, [confirm, refresh, selectDevice, selectedDeviceId])

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-3">
      {/* 상단 바 */}
      <div className="fm-panel flex flex-wrap items-center justify-between gap-3 px-3 py-2">
        <div className="flex items-center gap-3">
          <h1 className="text-sm font-semibold text-slate-100">Device &amp; Data Mapper</h1>
          <span className="text-[11px] text-slate-500">
            기기 {devices.length}대 · 포인트 {points.length}개
            {selectedDevice ? (
              <>
                {' '}
                · 선택 <span className="text-cyan-300">{selectedDevice.name}</span>
              </>
            ) : null}
          </span>
        </div>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={loading}
          className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
        >
          <RefreshCw size={11} className={loading ? 'animate-spin' : ''} />
          새로고침
        </button>
      </div>

      {(loadError || actionError) && (
        <div className="flex items-center gap-1.5 rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
          <AlertTriangle size={12} />
          {loadError ?? actionError}
        </div>
      )}

      {/* 본문 — 좌측 기기 목록 / 우측 포인트 테이블 */}
      <div className="flex min-h-0 flex-1 gap-3">
        <div className="w-[270px] shrink-0">
          <DeviceList
            devices={devices}
            selectedId={selectedDeviceId}
            onlineIds={onlineIds}
            pointCounts={pointCounts}
            onSelect={(id) => selectDevice(id)}
            onAdd={() => setDeviceModal({ open: true, device: null })}
            onEdit={(device) => setDeviceModal({ open: true, device })}
            onDelete={(device) => setConfirm({ kind: 'device', id: device.id, label: device.name })}
          />
        </div>

        <div className="flex min-w-0 flex-1 flex-col gap-3">
          <div className="min-h-[220px] flex-1">
            <DataPointTable
              deviceName={selectedDevice?.name ?? null}
              points={devicePoints}
              liveValues={liveValues}
              onAdd={() => setPointModal({ open: true, point: null, prefill: null })}
              onEdit={(point) => setPointModal({ open: true, point, prefill: null })}
              onDelete={(point) => setConfirm({ kind: 'point', id: point.id, label: point.name })}
            />
          </div>

          <div className="h-[330px] shrink-0">
            <ByteTester
              deviceId={selectedDeviceId}
              onPrefill={(prefill) => setPointModal({ open: true, point: null, prefill })}
            />
          </div>
        </div>
      </div>

      {/* 모달 */}
      <DeviceFormModal
        open={deviceModal.open}
        device={deviceModal.device}
        onClose={() => setDeviceModal({ open: false, device: null })}
        onSaved={handleSaved}
      />

      <DataPointFormModal
        open={pointModal.open}
        deviceId={selectedDeviceId}
        point={pointModal.point}
        prefill={pointModal.prefill}
        onClose={() => setPointModal({ open: false, point: null, prefill: null })}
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
            <h2 className="text-sm font-semibold text-slate-100">
              {confirm.kind === 'device' ? '기기 삭제' : '포인트 삭제'}
            </h2>
            <p className="mt-1.5 text-[12px] text-slate-400">
              <span className="font-medium text-slate-200">{confirm.label}</span> 을(를) 삭제합니다.
            </p>
            <p className="mt-1 text-[11px] text-amber-400/90">
              {confirm.kind === 'device'
                ? '이 기기의 데이터 포인트와 연결된 관계가 함께 삭제됩니다.'
                : '이 포인트를 참조하던 관계도 함께 삭제됩니다.'}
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
