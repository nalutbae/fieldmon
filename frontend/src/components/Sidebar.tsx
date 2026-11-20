import { Activity, Cpu, GitBranch, Settings as SettingsIcon, Waypoints } from 'lucide-react'
import type { ReactNode } from 'react'
import { TABS } from './tabs'
import { useFieldMon, selectAlarmCount, selectOnlineCount } from '../store'
import { Led } from './ui'

/** 좌측 사이드바 — 로고, 5개 탭 내비게이션, 하단 연결 상태 요약. */
export function Sidebar({ children }: { children: ReactNode }) {
  const activeTab = useFieldMon((s) => s.activeTab)
  const setActiveTab = useFieldMon((s) => s.setActiveTab)
  const status = useFieldMon((s) => s.status)
  const onlineCount = useFieldMon(selectOnlineCount)
  const alarmCount = useFieldMon(selectAlarmCount)
  const deviceCount = useFieldMon((s) => s.devices.length)

  const connTone = status === 'open' ? 'green' : status === 'closed' ? 'red' : 'amber'

  return (
    <aside className="flex h-full w-56 shrink-0 flex-col border-r border-fm-line bg-fm-panel/60">
      {/* 로고 */}
      <div className="flex items-center gap-2.5 border-b border-fm-line px-4 py-3.5">
        <div className="flex h-8 w-8 items-center justify-center rounded bg-cyan-500/10 ring-1 ring-cyan-500/30">
          <Cpu size={16} className="text-cyan-400" />
        </div>
        <div className="min-w-0">
          <div className="text-sm font-bold tracking-tight text-slate-100">FieldMon</div>
          <div className="truncate text-[10px] text-slate-500">Fieldbus Console v1.0</div>
        </div>
      </div>

      {/* 탭 내비게이션 */}
      <nav className="flex flex-col gap-0.5 p-2">
        {TABS.map((tab) => {
          const Icon = tab.icon
          const active = tab.id === activeTab
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              aria-current={active ? 'page' : undefined}
              title={tab.hint}
              className={`group flex items-center gap-2.5 rounded px-2.5 py-2 text-left transition-colors ${
                active
                  ? 'bg-cyan-500/10 text-cyan-300 ring-1 ring-cyan-500/25'
                  : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'
              }`}
            >
              <Icon size={15} className="shrink-0" />
              <span className="flex-1 truncate text-[13px] font-medium">{tab.label}</span>
              {tab.id === 'monitor' && alarmCount > 0 ? (
                <span className="rounded bg-red-500/20 px-1.5 py-0.5 font-mono text-[10px] text-red-300">
                  {alarmCount}
                </span>
              ) : null}
            </button>
          )
        })}
      </nav>

      {/* 본문 */}
      <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>

      {/* 하단 상태 */}
      <div className="border-t border-fm-line px-4 py-3">
        <div className="flex items-center gap-2">
          <Led tone={connTone} pulse={status === 'open'} />
          <span className="text-[11px] text-slate-400">
            {status === 'open' ? 'Telemetry 연결됨' : status === 'closed' ? '연결 끊김' : '연결 중'}
          </span>
        </div>
        <div className="mt-1.5 flex items-center gap-3 font-mono text-[10px] text-slate-600">
          <span className="flex items-center gap-1">
            <Activity size={10} />
            {onlineCount}/{deviceCount} online
          </span>
          <span className="flex items-center gap-1">
            <Waypoints size={10} />
            twin
          </span>
          <span className="flex items-center gap-1">
            <GitBranch size={10} />
            <SettingsIcon size={10} />
          </span>
        </div>
      </div>
    </aside>
  )
}
