import { useEffect } from 'react'
import { RefreshCw, Settings as SettingsIcon } from 'lucide-react'
import { useFieldMon } from '../store'
import { useSettings } from '../settingsStore'
import { Chip, TabHeader } from '../components/TabHeader'
import { SerialConfigPanel } from '../components/settings/SerialConfigPanel'
import { SimulatorPanel } from '../components/settings/SimulatorPanel'
import { DbPanel } from '../components/settings/DbPanel'
import { DatasetPanel } from '../components/settings/DatasetPanel'

/**
 * Tab 5 — Communication & DB Settings.
 *
 * 좌측: 시리얼 통신 설정 폼 (포트 · baudrate · 패리티 · 프레임 타임아웃)
 * 우측: 시뮬레이터 토글 (위) + DB 관리 (아래 — 통계 / 백업 / 초기화)
 *
 * 설정 값은 전역 WS 스냅샷에 없으므로 REST 로 따로 가져온다.
 * 시뮬레이터 토글은 전역 스토어(`useFieldMon.simulator`)를 재사용하므로
 * Tab1 상태 바의 스위치와 항상 같은 값을 보여준다.
 */
export function SettingsTab() {
  const refresh = useSettings((s) => s.refresh)
  const loading = useSettings((s) => s.loading)
  const config = useSettings((s) => s.config)
  const stats = useSettings((s) => s.stats)
  const simulator = useFieldMon((s) => s.simulator)

  // 최초 진입 시 설정 · 통계 · 최근 로그를 한 번에 로드한다.
  useEffect(() => {
    void refresh()
  }, [refresh])

  return (
    <div className="flex h-full min-h-0 flex-col gap-2 overflow-hidden p-2">
      <TabHeader
        icon={<SettingsIcon size={14} className="text-cyan-400" />}
        title="Communication & DB Settings"
        subtitle="시리얼 통신 파라미터 · 시뮬레이터 전환 · SQLite 백업/초기화"
        chips={
          <>
            <Chip
              label="Source"
              value={simulator ? 'SIM' : 'HW'}
              tone={simulator ? 'cyan' : 'amber'}
            />
            <Chip label="Port" value={config?.port ?? '—'} tone="slate" />
            <Chip label="Baud" value={config ? config.baudrate.toLocaleString() : '—'} tone="slate" />
            <Chip label="Logs" value={stats ? stats.telemetry_logs.toLocaleString() : '—'} tone="green" />
            <Chip label="Rel" value={stats ? String(stats.relations_active) : '—'} tone="violet" />
          </>
        }
        actions={
          <button
            type="button"
            onClick={() => void refresh()}
            disabled={loading}
            title="설정 · 통계 새로고침"
            className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[10px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
          >
            <RefreshCw size={10} className={loading ? 'animate-spin' : ''} />
            새로고침
          </button>
        }
      />

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-2 overflow-hidden xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <SerialConfigPanel />

        <div className="flex min-h-0 flex-col gap-2 overflow-y-auto">
          <SimulatorPanel />
          <DbPanel />
        </div>
      </div>

      {/* 데이터셋 프로파일 — 좌우 분할 아래 전체 너비.
          카드 4장이 한 줄로 접히면 높이가 낮지만, 좁은 화면에서는 2열로 접혀
          높이가 커진다. 그래서 상한(45%)을 두고 내부 스크롤로 absorbing 한다 —
          위쪽 그리드(시리얼 설정 폼)가 찌그러지지 않게. */}
      <div className="flex min-h-0 max-h-[45%] shrink-0 flex-col overflow-hidden">
        <DatasetPanel />
      </div>
    </div>
  )
}
