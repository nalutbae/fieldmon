import { useState } from 'react'
import { AlertTriangle, Cpu, FlaskConical } from 'lucide-react'
import { useFieldMon } from '../../store'
import { useSettings } from '../../settingsStore'

/**
 * 시뮬레이터 토글 (Tab 5 · 우측 상단).
 *
 * `POST /api/serial/simulator {enabled}` 를 호출한다.
 * 전역 스토어의 `toggleSimulator` 를 재사용하므로 Tab1 상태 바의 스위치와
 * 항상 같은 상태를 공유한다 (WS 스냅샷이 서버 실제 값을 덮어쓴다).
 */
export function SimulatorPanel() {
  const simulator = useFieldMon((s) => s.simulator)
  const toggleSimulator = useFieldMon((s) => s.toggleSimulator)
  const devicesOnline = useFieldMon((s) => s.devices.filter((d) => d.online).length)
  const port = useSettings((s) => s.config?.port ?? '')

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleToggle = async (next: boolean) => {
    setBusy(true)
    setError(null)
    try {
      await toggleSimulator(next)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="fm-panel flex flex-col">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <FlaskConical size={13} className="text-fm-violet" />
          Data Source
        </h2>
        <span
          className={`rounded border px-2 py-0.5 text-[10px] ${
            simulator
              ? 'border-cyan-500/30 bg-cyan-500/5 text-cyan-300'
              : 'border-amber-500/30 bg-amber-500/5 text-amber-300'
          }`}
        >
          {simulator ? 'SIMULATOR' : 'HARDWARE'}
        </span>
      </div>

      <div className="flex flex-col gap-3 p-3">
        {/* 토글 */}
        <div className="flex items-center gap-3">
          <button
            type="button"
            role="switch"
            aria-checked={simulator}
            aria-label="시뮬레이터 모드"
            disabled={busy}
            onClick={() => void handleToggle(!simulator)}
            className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-50 ${
              simulator ? 'bg-cyan-500/80' : 'bg-slate-700'
            }`}
          >
            <span
              className={`absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white transition-transform ${
                simulator ? 'translate-x-5' : ''
              }`}
            />
          </button>
          <div className="min-w-0">
            <div className="text-[13px] font-semibold text-slate-100">
              {simulator ? '시뮬레이터 가동 중' : '시뮬레이터 정지'}
            </div>
            <div className="text-[10px] text-slate-500">
              {simulator ? '가상 10대 설비에서 패킷을 생성합니다' : '실제 RS-485/RS-232 장치에서 수신합니다'}
            </div>
          </div>
        </div>

        {/* 안내 */}
        <div className="rounded border border-amber-500/25 bg-amber-500/5 px-2.5 py-2 text-[10px] leading-relaxed text-amber-200/80">
          <div className="mb-1 flex items-center gap-1.5 font-semibold text-amber-300">
            <AlertTriangle size={11} />
            시뮬레이터를 끄면 실기기가 있어야 동작합니다
          </div>
          설정된 포트
          {port ? <span className="mx-1 font-mono text-amber-300">{port}</span> : null}
          에 연결된 RS-485 어댑터가 없으면 패킷이 들어오지 않아 기기가 모두 오프라인이 됩니다.
          개발·데모에서는 시뮬레이터를 켠 채 사용하세요.
        </div>

        {/* 상태 */}
        <div className="flex items-center gap-2 border-t border-fm-line-soft pt-2 text-[11px] text-slate-500">
          <Cpu size={12} className="text-slate-600" />
          온라인 기기
          <span className="font-mono font-semibold text-slate-300">{devicesOnline}</span>
        </div>

        {error ? (
          <div className="rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
            {error}
          </div>
        ) : null}
      </div>
    </section>
  )
}
