import { AlertTriangle } from 'lucide-react'
import type { Device } from '../types'
import { formatValue } from '../lib/format'
import { MiniBar } from './MiniBar'
import { Led } from './ui'

/**
 * 기기 카드 1장.
 * 온라인 LED · 이름 · 슬레이브# · 포인트별 값+미니바/단위, 알람 포인트는 빨강.
 */
export function DeviceCard({
  device,
  selected,
  onSelect,
}: {
  device: Device
  selected?: boolean
  onSelect?: (id: number) => void
}) {
  const hasAlarm = device.alarms > 0

  return (
    <button
      type="button"
      onClick={() => onSelect?.(device.id)}
      aria-pressed={selected}
      className={`fm-panel group flex flex-col gap-2 p-3 text-left transition-colors ${
        selected ? 'border-cyan-500/60 bg-fm-panel-2' : 'hover:border-slate-600'
      } ${hasAlarm ? 'border-red-900/70' : ''}`}
    >
      {/* 헤더: LED + 이름 + 슬레이브 */}
      <div className="flex items-start gap-2">
        <Led
          tone={device.online ? (hasAlarm ? 'red' : 'green') : 'slate'}
          pulse={device.online && hasAlarm}
          title={device.online ? '온라인' : '오프라인'}
        />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold text-slate-100">{device.name}</div>
          <div className="truncate text-[11px] text-slate-500">{device.description}</div>
        </div>
        <span className="fm-label shrink-0 rounded border border-fm-line bg-fm-panel-2 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
          #{device.slave_address}
        </span>
      </div>

      {/* 포인트 목록 */}
      <div className="flex flex-col gap-1.5">
        {device.values.length === 0 ? (
          <div className="py-1 text-[11px] text-slate-600">데이터 없음</div>
        ) : (
          device.values.map((v) => (
            <div key={v.point_id} className="flex flex-col gap-1">
              <div className="flex items-baseline justify-between gap-2">
                <span className="flex min-w-0 items-center gap-1 truncate text-[11px] text-slate-400">
                  {v.alarm ? (
                    <AlertTriangle size={11} className="shrink-0 text-red-500" />
                  ) : null}
                  <span className="truncate">{v.name}</span>
                </span>
                <span
                  className={`fm-value shrink-0 text-[11px] ${
                    v.alarm ? 'font-semibold text-red-400' : 'text-slate-200'
                  }`}
                >
                  {formatValue(v)}
                </span>
              </div>
              <MiniBar value={v} />
            </div>
          ))
        )}
      </div>

      {/* 푸터: 알람 배지 */}
      {hasAlarm ? (
        <div className="mt-auto flex items-center gap-1 border-t border-red-900/50 pt-1.5 text-[10px] font-semibold text-red-400">
          <AlertTriangle size={11} />
          알림 {device.alarms}건
        </div>
      ) : null}
    </button>
  )
}
