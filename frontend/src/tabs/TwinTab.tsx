/**
 * Tab 4 — Digital Twin Workspace.
 *
 * 좌측: 3D 씬(DigitalTwinCanvas) / 우측: 선택 기기 상세 + 활성 관계 + 범례.
 * 데이터는 zustand 스토어(WS 스냅샷)에서 그대로 읽는다 — 별도 fetch 없음.
 */
import { useCallback, useMemo, useState, type ReactNode } from 'react'
import {
  AlertTriangle,
  Crosshair,
  GitBranch,
  Orbit,
  RotateCcw,
  Sparkles,
  Waypoints,
  Wifi,
  WifiOff,
} from 'lucide-react'
import { DigitalTwinCanvas } from '../components/three/DigitalTwinCanvas'
import { STATUS_HEX, alarmRangePosition, hexToRgba, resolveStatus } from '../components/three/twinColors'
import { formatValue } from '../lib/format'
import { selectLatestValues, useFieldMon } from '../store'
import type { DataPointValue, Device, Relation } from '../types'

export function TwinTab() {
  const devices = useFieldMon((s) => s.devices)
  const activeRelations = useFieldMon((s) => s.activeRelations)
  const selectedDeviceId = useFieldMon((s) => s.selectedDeviceId)
  const selectDevice = useFieldMon((s) => s.selectDevice)

  const [bloom, setBloom] = useState(true)
  const [autoRotate, setAutoRotate] = useState(false)
  const [resetSignal, setResetSignal] = useState(0)

  // 스냅샷마다 새 배열이 오지만 파생 Map 은 참조가 바뀌어도 내용이 같으면 재사용된다.
  const latestValues = useMemo(() => selectLatestValues(devices), [devices])

  const selected = useMemo(
    () => devices.find((d) => d.id === selectedDeviceId) ?? null,
    [devices, selectedDeviceId],
  )

  const relationDeviceIds = useMemo(() => {
    const set = new Set<number>()
    for (const rel of activeRelations) {
      if (rel.source_device_id != null) set.add(rel.source_device_id)
      if (rel.target_device_id != null) set.add(rel.target_device_id)
    }
    return set
  }, [activeRelations])

  const deviceName = useCallback(
    (id: number | null) => (id == null ? '—' : (devices.find((d) => d.id === id)?.name ?? `#${id}`)),
    [devices],
  )

  const onlineCount = devices.reduce((n, d) => n + (d.online ? 1 : 0), 0)
  const alarmCount = devices.reduce((n, d) => n + d.alarms, 0)

  // 같은 기기를 다시 클릭하면 선택 해제 (Tab1 카드 동작과 동일)
  const handleSelect = useCallback(
    (id: number | null) => {
      selectDevice(id != null && id === selectedDeviceId ? null : id)
    },
    [selectDevice, selectedDeviceId],
  )

  return (
    <div data-testid="twin-tab" className="flex h-full min-h-0 flex-col gap-3 p-3">
      {/* ---------- 헤더 ---------- */}
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded border border-fm-line bg-fm-panel">
            <Waypoints size={15} className="text-fm-cyan" />
          </span>
          <div>
            <h1 className="text-sm font-semibold text-slate-100">Digital Twin Workspace</h1>
            <p className="text-[10px] text-slate-500">3D 설비 배치 · 실시간 상태 · 데이터 흐름</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Chip tone="cyan" label="온라인" value={`${onlineCount}/${devices.length}`} />
          <Chip tone={alarmCount > 0 ? 'red' : 'slate'} label="알람" value={String(alarmCount)} />
          <Chip
            tone={activeRelations.length > 0 ? 'violet' : 'slate'}
            label="활성 관계"
            value={String(activeRelations.length)}
          />
          <div className="mx-1 h-5 w-px bg-fm-line" />
          <ToolButton active={autoRotate} onClick={() => setAutoRotate((v) => !v)} title="자동 회전">
            <Orbit size={13} />
            회전
          </ToolButton>
          <ToolButton active={bloom} onClick={() => setBloom((v) => !v)} title="Bloom 후처리">
            <Sparkles size={13} />
            Bloom
          </ToolButton>
          <ToolButton onClick={() => setResetSignal((n) => n + 1)} title="카메라 시점 초기화">
            <RotateCcw size={13} />
            시점
          </ToolButton>
        </div>
      </header>

      {/* ---------- 본문 ---------- */}
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section className="fm-panel relative h-[52vh] min-h-[340px] min-w-0 overflow-hidden lg:h-auto lg:min-h-0 lg:flex-1">
          <DigitalTwinCanvas
            devices={devices}
            latestValues={latestValues}
            activeRelations={activeRelations}
            onSelectDevice={handleSelect}
            selectedDeviceId={selectedDeviceId}
            bloom={bloom}
            autoRotate={autoRotate}
            resetSignal={resetSignal}
          />

          {/* 범례 — 캔버스 위 오버레이 */}
          <div className="pointer-events-none absolute top-3 right-3 flex flex-col gap-1 rounded border border-fm-line/70 bg-fm-bg/85 px-2.5 py-2 backdrop-blur">
            <span className="fm-label mb-0.5">STATE</span>
            <LegendRow color={STATUS_HEX.normal} text="정상 · 알람 없음" />
            <LegendRow color={STATUS_HEX.warning} text="경계 · 알람 1개" />
            <LegendRow color={STATUS_HEX.critical} text="경보 · 알람 2개+ / 관계" />
            <LegendRow color="#475569" text="오프라인" />
          </div>
        </section>

        <aside className="flex min-h-0 w-full shrink-0 flex-col gap-3 lg:w-[344px]">
          <DevicePanel
            device={selected}
            devices={devices}
            relationActive={selected ? relationDeviceIds.has(selected.id) : false}
            onSelect={handleSelect}
          />
          <RelationsPanel
            relations={activeRelations}
            deviceName={deviceName}
            onSelectDevice={handleSelect}
          />
        </aside>
      </div>
    </div>
  )
}

// ======================================================================
// 헤더 부품
// ======================================================================

function Chip({ label, value, tone }: { label: string; value: string; tone: 'cyan' | 'red' | 'violet' | 'slate' }) {
  const toneClass = {
    cyan: 'border-cyan-500/30 bg-cyan-500/5 text-cyan-300',
    red: 'border-red-500/30 bg-red-500/5 text-red-300',
    violet: 'border-violet-500/30 bg-violet-500/5 text-violet-300',
    slate: 'border-fm-line bg-fm-panel text-slate-400',
  }[tone]

  return (
    <span className={`flex items-center gap-1.5 rounded border px-2 py-1 text-[10px] ${toneClass}`}>
      <span className="tracking-[0.1em] text-slate-500 uppercase">{label}</span>
      <span className="font-mono text-[11px] font-semibold tabular-nums">{value}</span>
    </span>
  )
}

function ToolButton({
  children,
  onClick,
  active = false,
  title,
}: {
  children: ReactNode
  onClick: () => void
  active?: boolean
  title: string
}) {
  return (
    <button
      type="button"
      title={title}
      aria-pressed={active}
      onClick={onClick}
      className={`flex items-center gap-1 rounded border px-2 py-1 text-[10px] transition-colors ${
        active
          ? 'border-fm-cyan/40 bg-fm-cyan/10 text-cyan-300'
          : 'border-fm-line bg-fm-panel text-slate-400 hover:border-slate-600 hover:text-slate-200'
      }`}
    >
      {children}
    </button>
  )
}

function LegendRow({ color, text }: { color: string; text: string }) {
  return (
    <span className="flex items-center gap-1.5 text-[10px] text-slate-400">
      <span
        className="inline-block h-1.5 w-1.5 rounded-full"
        style={{ backgroundColor: color, boxShadow: `0 0 6px ${hexToRgba(color, 0.8)}` }}
      />
      {text}
    </span>
  )
}

// ======================================================================
// 기기 상세 패널
// ======================================================================

function DevicePanel({
  device,
  devices,
  relationActive,
  onSelect,
}: {
  device: Device | null
  devices: Device[]
  relationActive: boolean
  onSelect: (id: number | null) => void
}) {
  return (
    <div className="fm-panel flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-[11px] font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <Crosshair size={13} className="text-slate-500" />
          선택 기기
        </h2>
        {device ? (
          <button
            type="button"
            onClick={() => onSelect(null)}
            className="rounded px-1.5 py-0.5 font-mono text-[10px] text-slate-500 hover:bg-slate-800/60 hover:text-slate-300"
          >
            선택 해제
          </button>
        ) : null}
      </div>

      {device ? (
        <DeviceDetail device={device} relationActive={relationActive} />
      ) : (
        <DevicePicker devices={devices} onSelect={onSelect} />
      )}
    </div>
  )
}

function DeviceDetail({ device, relationActive }: { device: Device; relationActive: boolean }) {
  const status = resolveStatus(device.alarms, relationActive)
  const accent = device.online ? STATUS_HEX[status] : '#475569'
  const points = device.values

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="border-b border-fm-line-soft px-3 py-2.5" data-testid="twin-selected-device">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span
                className="inline-block h-2 w-2 shrink-0 rounded-full"
                style={{ backgroundColor: accent, boxShadow: `0 0 8px ${hexToRgba(accent, 0.8)}` }}
              />
              <h3 className="truncate text-[13px] font-semibold text-slate-100">{device.name}</h3>
            </div>
            <p className="mt-0.5 truncate text-[10px] text-slate-500">{device.description}</p>
          </div>
          <StatusTag status={status} online={device.online} />
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] text-slate-500">
          <span>SLAVE #{String(device.slave_address).padStart(2, '0')}</span>
          <span>
            POS {device.pos_x.toFixed(1)}, {device.pos_y.toFixed(1)}, {device.pos_z.toFixed(1)}
          </span>
          <span className={device.online ? 'text-emerald-400/80' : 'text-slate-600'}>
            {device.online ? (
              <span className="flex items-center gap-1">
                <Wifi size={10} /> ONLINE
              </span>
            ) : (
              <span className="flex items-center gap-1">
                <WifiOff size={10} /> OFFLINE
              </span>
            )}
          </span>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="flex items-center justify-between px-3 py-1.5">
          <span className="fm-label">포인트 ({points.length})</span>
          {device.alarms > 0 ? (
            <span className="flex items-center gap-1 rounded border border-red-500/30 bg-red-500/5 px-1.5 py-0.5 font-mono text-[10px] text-red-300">
              <AlertTriangle size={10} /> ALARM {device.alarms}
            </span>
          ) : null}
        </div>

        {points.length === 0 ? (
          <p className="px-3 py-4 text-center text-[11px] text-slate-600">측정값이 아직 없습니다.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-fm-line-soft/70">
            {points.map((p) => (
              <PointRow key={p.point_id} point={p} />
            ))}
          </ul>
        )}
      </div>

      {relationActive ? (
        <div className="flex items-center gap-1.5 border-t border-violet-500/20 bg-violet-500/5 px-3 py-1.5 text-[10px] text-violet-300">
          <GitBranch size={11} />
          활성 데이터 관계에 포함된 기기입니다 — 흐름선이 표시됩니다.
        </div>
      ) : null}
    </div>
  )
}

function PointRow({ point }: { point: DataPointValue }) {
  const position = alarmRangePosition(point.value, point.min, point.max)
  const tone = point.alarm ? '#ef4444' : '#34d399'

  return (
    <li className="px-3 py-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate text-[11px] text-slate-300">{point.name}</span>
        <span
          className={`shrink-0 font-mono text-[11px] tabular-nums ${
            point.alarm ? 'font-semibold text-red-400' : 'text-slate-200'
          }`}
        >
          {formatValue(point)}
          {point.alarm ? (
            <span className="ml-1 text-[9px] tracking-wide text-red-400/80 uppercase">
              {point.alarm}
            </span>
          ) : null}
        </span>
      </div>

      {position == null ? (
        <div className="mt-1 flex items-center justify-between font-mono text-[9px] text-slate-600">
          <span>임계값 없음</span>
          {point.max != null ? <span>max {point.max}</span> : null}
          {point.min != null ? <span>min {point.min}</span> : null}
        </div>
      ) : (
        <div className="mt-1.5">
          <div className="relative h-1 w-full overflow-hidden rounded-full bg-slate-800/80">
            <div
              className="absolute inset-y-0 left-0 rounded-full opacity-30"
              style={{ width: `${position * 100}%`, backgroundColor: tone }}
            />
            <div
              className="absolute top-1/2 h-2.5 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full"
              style={{ left: `${position * 100}%`, backgroundColor: tone, boxShadow: `0 0 6px ${tone}` }}
            />
          </div>
          <div className="mt-0.5 flex justify-between font-mono text-[9px] text-slate-600">
            <span>{point.min}</span>
            <span className="text-slate-500">
              {Math.round(position * 100)}%
            </span>
            <span>{point.max}</span>
          </div>
        </div>
      )}
    </li>
  )
}

function StatusTag({ status, online }: { status: ReturnType<typeof resolveStatus>; online: boolean }) {
  if (!online) {
    return (
      <span className="shrink-0 rounded border border-slate-700 bg-slate-800/60 px-1.5 py-0.5 font-mono text-[9px] tracking-wide text-slate-500">
        OFFLINE
      </span>
    )
  }
  const map = {
    normal: { text: 'NORMAL', cls: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' },
    warning: { text: 'WARN', cls: 'border-amber-500/30 bg-amber-500/10 text-amber-300' },
    critical: { text: 'CRITICAL', cls: 'border-red-500/30 bg-red-500/10 text-red-300' },
  }[status]

  return (
    <span className={`shrink-0 rounded border px-1.5 py-0.5 font-mono text-[9px] tracking-wide ${map.cls}`}>
      {map.text}
    </span>
  )
}

/** 선택된 기기가 없을 때 — 3D 를 조작하지 않아도 선택할 수 있는 목록 */
function DevicePicker({ devices, onSelect }: { devices: Device[]; onSelect: (id: number | null) => void }) {
  if (devices.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-1.5 p-6 text-center">
        <WifiOff size={16} className="text-slate-600" />
        <p className="text-[11px] text-slate-500">기기 데이터를 기다리는 중…</p>
      </div>
    )
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <p className="px-3 py-2 text-[10px] text-slate-500">
        3D 씬에서 기기를 클릭하거나, 아래 목록에서 선택하세요.
      </p>
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-1 overflow-y-auto px-2 pb-2">
        {devices.map((d) => (
          <button
            key={d.id}
            type="button"
            data-testid={`twin-device-chip-${d.id}`}
            onClick={() => onSelect(d.id)}
            className="flex items-center justify-between gap-2 rounded border border-fm-line-soft bg-fm-panel-2/60 px-2 py-1.5 text-left transition-colors hover:border-fm-cyan/40 hover:bg-fm-panel-2"
          >
            <span className="flex min-w-0 items-center gap-1.5">
              <span
                className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                style={{
                  backgroundColor: d.online ? (d.alarms > 0 ? STATUS_HEX.warning : STATUS_HEX.normal) : '#475569',
                }}
              />
              <span className="truncate text-[11px] text-slate-300">{d.name}</span>
            </span>
            <span className="shrink-0 font-mono text-[10px] text-slate-500">
              #{String(d.slave_address).padStart(2, '0')}
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}

// ======================================================================
// 활성 관계 패널
// ======================================================================

function RelationsPanel({
  relations,
  deviceName,
  onSelectDevice,
}: {
  relations: Relation[]
  deviceName: (id: number | null) => string
  onSelectDevice: (id: number | null) => void
}) {
  return (
    <div className="fm-panel flex max-h-[260px] shrink-0 flex-col overflow-hidden">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-[11px] font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <GitBranch size={13} className="text-slate-500" />
          활성 데이터 흐름
        </h2>
        <span
          className="font-mono text-[10px] text-slate-500"
          data-testid="twin-relation-count"
        >
          {relations.length}
        </span>
      </div>

      {relations.length === 0 ? (
        <p className="px-3 py-4 text-center text-[11px] text-slate-600">
          조건을 만족하는 관계가 없습니다.
          <br />
          <span className="text-[10px] text-slate-700">시뮬레이터 임계값을 넘으면 흐름선이 나타납니다.</span>
        </p>
      ) : (
        <ul className="min-h-0 flex-1 divide-y divide-fm-line-soft/70 overflow-y-auto">
          {relations.map((rel) => {
            const accent = /^#[0-9a-f]{6}$/i.test(rel.color) ? rel.color : '#22d3ee'
            return (
              <li key={rel.id}>
                <button
                  type="button"
                  onClick={() => onSelectDevice(rel.source_device_id)}
                  className="flex w-full flex-col gap-1 px-3 py-2 text-left hover:bg-slate-800/40"
                >
                  <span className="flex items-center gap-1.5">
                    <span
                      className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                      style={{ backgroundColor: accent, boxShadow: `0 0 6px ${accent}` }}
                    />
                    <span className="truncate text-[11px] text-slate-300">{rel.description}</span>
                  </span>
                  <span className="truncate font-mono text-[10px] text-slate-500">
                    {deviceName(rel.source_device_id)} → {deviceName(rel.target_device_id)}
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
