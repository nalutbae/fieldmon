import { useEffect, useState } from 'react'
import { AlertTriangle, Check, Database, Download, HardDriveDownload, RefreshCw, RotateCcw } from 'lucide-react'
import { downloadDbBackup } from '../../store'
import { useFieldMon } from '../../store'
import { useSettings } from '../../settingsStore'
import { useDataset } from '../../datasetStore'
import { Modal } from '../Modal'

/**
 * DB 관리 패널 (Tab 5 · 우측 하단).
 *
 * - 통계: telemetry_logs 건수, 마지막 패킷 시각 (`/api/stats`, `/api/logs?limit=1`)
 * - 백업: `GET /api/db/backup` → 브라우저 다운로드 (백엔드가 FileResponse 를 준다)
 * - 초기화: `POST /api/db/load-dataset {name:'factory'}` → 확인 다이얼로그를 거쳐
 *   **기본 공장 데이터로 리셋** (현재 활성 프로파일이 아니라 factory 로 되돌린다)
 *
 * "초기화" 버튼은 데이터셋 전환과 헷갈릴 수 있어 라벨을 "기본 공장 데이터로
 * 리셋" 으로 명시했다. 다른 프로파일(water/building/blank)로 갈아끼우는 것은
 * Tab 5 의 데이터셋 패널이 담당한다.
 *
 * 총 패킷 / 온라인 기기는 WS 스냅샷에서 바로 읽어 실시간으로 움직이고,
 * DB 전용 숫자(로그 건수 · 마지막 패킷 시각)는 3초 폴링으로 갱신한다.
 */

/** DB 통계 폴링 주기(ms). */
const STATS_POLL_MS = 3000

export function DbPanel() {
  const stats = useSettings((s) => s.stats)
  const lastLog = useSettings((s) => s.lastLog)
  const refresh = useSettings((s) => s.refresh)
  const refreshStats = useSettings((s) => s.refreshStats)
  const setLastAction = useSettings((s) => s.setLastAction)
  const loading = useSettings((s) => s.loading)

  // WS 스냅샷 기반 실시간 값
  const totalPackets = useFieldMon((s) => s.totalPackets)
  const devices = useFieldMon((s) => s.devices)
  const devicesOnline = devices.reduce((n, d) => n + (d.online ? 1 : 0), 0)
  const devicesTotal = devices.length || (stats?.devices_total ?? 0)

  const [backupBusy, setBackupBusy] = useState(false)
  const [backupName, setBackupName] = useState<string | null>(null)
  const [resetOpen, setResetOpen] = useState(false)
  const [resetBusy, setResetBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // 데이터셋 전환 로직을 공유한다 — 전환 후 캐시 갱신(패킷·Tab2/3 목록·통계)과
  // 성공 토스트까지 한 곳에서 처리된다.
  const switchTo = useDataset((s) => s.switchTo)
  const switching = useDataset((s) => s.switching)

  // DB 전용 통계 자동 갱신 — 탭이 백그라운드면 폴링을 멈춘다.
  // 탭이 다시 보이면 3초를 기다리지 않고 곧바로 한 번 갱신한다.
  useEffect(() => {
    const tick = () => {
      if (!document.hidden) void refreshStats()
    }
    const onVisibility = () => {
      if (!document.hidden) void refreshStats()
    }
    const id = window.setInterval(tick, STATS_POLL_MS)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.clearInterval(id)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [refreshStats])

  const runBackup = async () => {
    setBackupBusy(true)
    setError(null)
    try {
      const filename = await downloadDbBackup()
      setBackupName(filename)
      setLastAction(`백업 완료 · ${filename}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBackupBusy(false)
    }
  }

  const runReset = async () => {
    setResetBusy(true)
    setError(null)
    try {
      // "기본 공장 데이터로 리셋" — 현재 활성 프로파일이 아니라 항상 factory 로
      // 되돌린다. (백엔드의 /api/db/reset 는 활성 프로파일을 따라가므로
      //  라벨과 동작이 어긋나지 않도록 load-dataset 을 쓴다.)
      await switchTo('factory')
      setResetOpen(false)
      setLastAction('기본 공장 데이터로 리셋되었습니다.')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setResetOpen(false)
    } finally {
      setResetBusy(false)
    }
  }

  return (
    <section className="fm-panel flex min-h-0 flex-col">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <Database size={13} className="text-fm-green" />
          Database Management
          <span className="flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/5 px-1.5 py-0.5 text-[9px] font-medium tracking-[0.14em] text-emerald-300">
            <span className="fm-led animate-pulse bg-emerald-400" />
            LIVE
          </span>
        </h2>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={loading}
          title="통계 새로고침"
          className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[10px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
        >
          <RefreshCw size={10} className={loading ? 'animate-spin' : ''} />
          새로고침
        </button>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
        {error ? (
          <div className="flex items-start gap-1.5 rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
            <AlertTriangle size={12} className="mt-0.5 shrink-0" />
            <span className="min-w-0 break-words">{error}</span>
          </div>
        ) : null}

        {/* 통계 */}
        <div className="grid grid-cols-2 gap-2">
          <StatBox
            label="Telemetry Logs"
            value={stats ? stats.telemetry_logs.toLocaleString() : '—'}
            unit="건"
            hint="수신 패킷 로그 누적 건수"
          />
          <StatBox
            label="Last Packet"
            value={stats?.last_packet_ts ?? '—'}
            hint="마지막 패킷 수신 시각"
          />
          <StatBox
            label="Total Packets"
            value={totalPackets.toLocaleString()}
            unit="개"
            hint="서버 시작 이후 수신 패킷 (로그 보관분과 별개)"
          />
          <StatBox
            label="Devices"
            value={`${devicesOnline}/${devicesTotal}`}
            hint="온라인 / 등록 기기"
          />
        </div>

        {/* 마지막 로그 요약 */}
        {lastLog ? (
          <div className="rounded border border-fm-line bg-fm-panel-2/60 px-2.5 py-2">
            <div className="fm-label mb-1">최근 수신 프레임</div>
            <div className="truncate font-mono text-[10px] text-slate-500">{lastLog.raw_hex}</div>
            <div className="mt-1 truncate text-[10px] text-slate-600">
              {lastLog.device_name ?? `device ${lastLog.device_id}`} · {lastLog.ts} ·{' '}
              {lastLog.parsed.length}개 포인트 해석
            </div>
          </div>
        ) : null}

        {/* 백업 */}
        <div className="rounded border border-fm-line bg-fm-panel-2/40 p-2.5">
          <div className="mb-1.5 flex items-center gap-1.5">
            <HardDriveDownload size={12} className="text-fm-cyan" />
            <span className="text-[12px] font-semibold text-slate-200">SQLite 백업</span>
          </div>
          <p className="mb-2 text-[10px] leading-relaxed text-slate-500">
            현재 DB의 일관된 스냅샷을 SQLite 백업 API로 만들어 파일로 내려받습니다.
            실행 중인 DB 파일을 그대로 복사하지 않으므로 커밋 중간의 깨진 상태가 담기지 않습니다.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void runBackup()}
              disabled={backupBusy}
              className="flex items-center gap-1.5 rounded bg-cyan-600/80 px-3 py-1.5 text-[12px] font-semibold text-white transition-colors hover:bg-cyan-500 disabled:opacity-40"
            >
              <Download size={12} />
              {backupBusy ? '백업 중…' : '백업 파일 다운로드'}
            </button>
            {backupName ? (
              <span className="flex min-w-0 items-center gap-1 text-[10px] text-emerald-300">
                <Check size={11} className="shrink-0" />
                <span className="truncate font-mono">{backupName}</span>
              </span>
            ) : null}
          </div>
        </div>

        {/* 초기화 */}
        <div className="rounded border border-red-900/50 bg-red-500/5 p-2.5">
          <div className="mb-1.5 flex items-center gap-1.5">
            <RotateCcw size={12} className="text-red-400" />
            <span className="text-[12px] font-semibold text-slate-200">기본 공장 데이터 리셋</span>
          </div>
          <p className="mb-2 text-[10px] leading-relaxed text-slate-500">
            기기·포인트·관계와 수신 로그를 <span className="text-red-300">기본 공장 데이터
            (factory)</span> 로 되돌리고 AUTOINCREMENT 카운터까지 되돌립니다. 작업 중
            만든 설정은 모두 사라집니다.
            <span className="text-slate-600"> (다른 데이터셋으로 전환은 위 데이터셋 패널을
            사용하세요.)</span>
          </p>
          <button
            type="button"
            onClick={() => setResetOpen(true)}
            disabled={switching !== null}
            className="flex items-center gap-1.5 rounded border border-red-700/60 bg-red-600/15 px-3 py-1.5 text-[12px] font-semibold text-red-300 transition-colors hover:bg-red-600/25 disabled:opacity-50"
          >
            <RotateCcw size={12} />
            기본 공장 데이터로 리셋
          </button>
        </div>
      </div>

      {/* 초기화 확인 다이얼로그 */}
      <Modal
        open={resetOpen}
        title="기본 공장 데이터로 리셋할까요?"
        subtitle="factory · 기기 10대 / 포인트 22개 / 관계 4건"
        onClose={() => (resetBusy ? undefined : setResetOpen(false))}
        width="max-w-md"
        footer={
          <>
            <button
              type="button"
              onClick={() => setResetOpen(false)}
              disabled={resetBusy}
              className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
            >
              취소
            </button>
            <button
              type="button"
              onClick={() => void runReset()}
              disabled={resetBusy}
              className="rounded bg-red-600/80 px-3 py-1.5 text-[12px] font-semibold text-white transition-colors hover:bg-red-500 disabled:opacity-50"
            >
              {resetBusy ? '리셋 중…' : '리셋 실행'}
            </button>
          </>
        }
      >
        <div className="flex flex-col gap-2.5">
          <div className="flex items-start gap-2 rounded border border-red-900/60 bg-red-500/10 px-2.5 py-2 text-[11px] leading-relaxed text-red-200">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" />
            <span>
              <span className="font-semibold text-red-300">현재 데이터(텔레메트리 로그 포함)가
              모두 삭제됩니다.</span> 기본 공장 데이터로 되돌아갑니다. 계속할까요?
            </span>
          </div>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-[11px] text-slate-400">
            <li>등록된 기기 {stats?.devices_total ?? '—'}대 및 데이터 포인트</li>
            <li>데이터 상관관계 (관계 빌더에서 만든 링크 포함)</li>
            <li>수신 telemetry 로그 {stats?.telemetry_logs.toLocaleString() ?? '—'}건</li>
          </ul>
          <p className="text-[10px] text-slate-600">
            되돌릴 수 없습니다. 먼저 백업을 받아두는 것을 권장합니다.
          </p>
        </div>
      </Modal>
    </section>
  )
}

/** 통계 한 칸. */
function StatBox({
  label,
  value,
  unit,
  hint,
}: {
  label: string
  value: string
  unit?: string
  hint?: string
}) {
  return (
    <div className="rounded border border-fm-line bg-fm-panel-2/40 px-2.5 py-2">
      <div className="fm-label">{label}</div>
      <div className="mt-0.5 font-mono text-[13px] font-semibold text-slate-100">
        {value}
        {unit ? <span className="ml-1 text-[10px] font-normal text-slate-500">{unit}</span> : null}
      </div>
      {hint ? <div className="mt-0.5 text-[9px] leading-tight text-slate-600">{hint}</div> : null}
    </div>
  )
}
