import { Boxes } from 'lucide-react'
import { useFieldMon } from '../store'
import { DeviceCard } from '../components/DeviceCard'
import { RawHexConsole } from '../components/RawHexConsole'
import { StatusBar } from '../components/StatusBar'

/**
 * Tab 1 — Live Monitor.
 * 상단 상태 바 + 기기 카드 그리드 + Raw Hex 콘솔.
 */
export function MonitorTab() {
  const devices = useFieldMon((s) => s.devices)
  const packets = useFieldMon((s) => s.packets)
  const selectedDeviceId = useFieldMon((s) => s.selectedDeviceId)
  const selectDevice = useFieldMon((s) => s.selectDevice)

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-3">
      <StatusBar />

      {/* 기기 카드 그리드 */}
      <div className="fm-scroll min-h-0 flex-1 overflow-y-auto">
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
          {devices.length === 0 ? (
            <div className="fm-panel col-span-full flex flex-col items-center gap-2 p-10 text-slate-600">
              <Boxes size={22} />
              <span className="text-xs">기기 데이터를 기다리는 중…</span>
            </div>
          ) : (
            devices.map((d) => (
              <DeviceCard
                key={d.id}
                device={d}
                selected={selectedDeviceId === d.id}
                onSelect={(id) => selectDevice(selectedDeviceId === id ? null : id)}
              />
            ))
          )}
        </div>
      </div>

      {/* Raw Hex 콘솔 */}
      <div className="h-[240px] shrink-0">
        <RawHexConsole packets={packets} />
      </div>
    </div>
  )
}
