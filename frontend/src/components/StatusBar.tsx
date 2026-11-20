import { Activity, AlertTriangle, Cpu, Radio, RotateCw, Wifi, WifiOff } from 'lucide-react'
import { useFieldMon, selectAlarmCount, selectOnlineCount } from '../store'
import { Led, Stat } from './ui'

/**
 * 상단 상태 바.
 * 연결 상태 · 패킷 수/s · 온라인 기기 수 · 알람 수 · 시뮬레이터 토글.
 */
export function StatusBar() {
  const status = useFieldMon((s) => s.status)
  const reconnectAttempt = useFieldMon((s) => s.reconnectAttempt)
  const rate = useFieldMon((s) => s.packetsPerSecond)
  const totalPackets = useFieldMon((s) => s.totalPackets)
  const uptimeS = useFieldMon((s) => s.uptimeS)
  const simulator = useFieldMon((s) => s.simulator)
  const toggleSimulator = useFieldMon((s) => s.toggleSimulator)
  const reconnectNow = useFieldMon((s) => s.reconnectNow)
  const onlineCount = useFieldMon(selectOnlineCount)
  const alarmCount = useFieldMon(selectAlarmCount)
  const deviceCount = useFieldMon((s) => s.devices.length)

  const conn = {
    idle: { label: '대기', tone: 'slate' as const, icon: <WifiOff size={13} /> },
    connecting: { label: '연결 중', tone: 'amber' as const, icon: <RotateCw size={13} className="animate-spin" /> },
    open: { label: '연결됨', tone: 'green' as const, icon: <Wifi size={13} /> },
    reconnecting: { label: `재연결 ${reconnectAttempt}회`, tone: 'amber' as const, icon: <RotateCw size={13} className="animate-spin" /> },
    closed: { label: '연결 끊김', tone: 'red' as const, icon: <WifiOff size={13} /> },
  }[status]

  return (
    <div className="fm-panel flex flex-wrap items-stretch divide-x divide-fm-line-soft">
      {/* 연결 상태 */}
      <div className="flex min-w-[190px] flex-1 items-center gap-2.5 px-3 py-2">
        <Led tone={conn.tone} pulse={status === 'connecting' || status === 'reconnecting'} />
        <div className="flex min-w-0 flex-col">
          <span className="fm-label">Telemetry Link</span>
          <span className="flex items-center gap-1.5 text-sm font-semibold text-slate-100">
            {conn.icon}
            {conn.label}
          </span>
        </div>
        {status === 'closed' || status === 'reconnecting' ? (
          <button
            type="button"
            onClick={reconnectNow}
            className="ml-auto rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-cyan-600 hover:text-cyan-300"
          >
            재연결
          </button>
        ) : null}
      </div>

      {/* 수치 통계들 */}
      <div className="flex items-stretch divide-x divide-fm-line-soft">
        <Stat
          label="패킷/초"
          value={rate.toFixed(1)}
          unit="pps"
          tone="cyan"
          icon={<Activity size={10} />}
        />
        <Stat
          label="누적 패킷"
          value={totalPackets.toLocaleString()}
          tone="default"
          icon={<Radio size={10} />}
        />
        <Stat
          label="온라인 기기"
          value={`${onlineCount}/${deviceCount}`}
          tone={onlineCount > 0 ? 'green' : 'default'}
          icon={<Cpu size={10} />}
        />
        <Stat
          label="알람"
          value={alarmCount}
          tone={alarmCount > 0 ? 'red' : 'default'}
          icon={<AlertTriangle size={10} />}
        />
        <Stat label="업타임" value={formatUptime(uptimeS)} tone="default" />
      </div>

      {/* 시뮬레이터 토글 */}
      <div className="flex items-center gap-2.5 px-3 py-2">
        <div className="flex flex-col">
          <span className="fm-label">Simulator</span>
          <span className={`text-sm font-semibold ${simulator ? 'text-cyan-300' : 'text-slate-500'}`}>
            {simulator ? '가동 중' : '정지'}
          </span>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={simulator}
          aria-label="시뮬레이터 토글"
          onClick={() => {
            void toggleSimulator(!simulator).catch(() => {
              /* 서버가 거부하면 스냅샷이 곧 이전 상태로 되돌린다 */
            })
          }}
          className={`relative h-5 w-9 rounded-full transition-colors ${
            simulator ? 'bg-cyan-500/80' : 'bg-slate-700'
          }`}
        >
          <span
            className={`absolute top-0.5 left-0.5 h-4 w-4 rounded-full bg-white transition-transform ${
              simulator ? 'translate-x-4' : ''
            }`}
          />
        </button>
      </div>
    </div>
  )
}

function formatUptime(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  if (h > 0) return `${h}h ${m}m`
  if (m > 0) return `${m}m ${sec}s`
  return `${sec}s`
}
