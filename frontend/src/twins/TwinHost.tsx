/**
 * TwinHost — 트윈 모듈 하나를 불러와 마운트하고, 표준 헤더(제목·상태 칩·버튼)를 그린다.
 *
 * 수명 주기:  load() → createTwinContext() → module.mount(ctx) → … → handle.dispose() → ctx 정리
 * 선택 동기화: 스토어의 selectedDeviceId 가 바뀌면 handle.focusDevice(id)
 */
import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, RotateCcw, Waypoints } from 'lucide-react'
import { useFieldMon } from '../store'
import { useToast } from '../toastStore'
import { SNAPSHOT_STALE_MS, createTwinContext } from './context'
import { TWIN_CONTRACT_VERSION, type TwinAction, type TwinChip, type TwinHandle, type TwinModule, type TwinRegistration, type TwinTone } from './types'

const TONE: Record<TwinTone, string> = {
  cyan: 'border-cyan-500/30 bg-cyan-500/5 text-cyan-300',
  green: 'border-emerald-500/30 bg-emerald-500/5 text-emerald-300',
  amber: 'border-amber-500/30 bg-amber-500/5 text-amber-300',
  red: 'border-red-500/30 bg-red-500/5 text-red-300',
  violet: 'border-violet-500/30 bg-violet-500/5 text-violet-300',
  slate: 'border-fm-line bg-fm-panel text-slate-400',
}

type Phase = { kind: 'loading' } | { kind: 'ready'; module: TwinModule } | { kind: 'error'; message: string }

export function TwinHost({ registration, onFallback }: { registration: TwinRegistration; onFallback: () => void }) {
  const hostRef = useRef<HTMLDivElement>(null)
  const handleRef = useRef<TwinHandle | null>(null)
  const [phase, setPhase] = useState<Phase>({ kind: 'loading' })
  const [chips, setChips] = useState<TwinChip[]>([])
  const [actions, setActions] = useState<TwinAction[]>([])
  const [issues, setIssues] = useState<string[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)

  // ── 마운트 / 해제
  useEffect(() => {
    const host = hostRef.current
    if (!host) return
    let cancelled = false
    let handle: TwinHandle | null = null
    let destroyCtx: (() => void) | null = null
    setPhase({ kind: 'loading' })

    ;(async () => {
      try {
        const mod = (await registration.load()).default
        if (cancelled) return
        if (mod.contract !== TWIN_CONTRACT_VERSION)
          console.warn(`[twin:${mod.id}] 규격 버전 ${mod.contract} ≠ 프레임워크 ${TWIN_CONTRACT_VERSION}`)
        const { ctx, destroy } = createTwinContext(host, { id: mod.id, title: mod.title }, { setChips, setActions, setIssues })
        destroyCtx = destroy
        handle = await mod.mount(ctx)
        if (cancelled) {
          handle.dispose()
          return
        }
        handleRef.current = handle
        setPhase({ kind: 'ready', module: mod })
        const sel = useFieldMon.getState().selectedDeviceId
        if (sel != null) handle.focusDevice?.(sel)
        if (import.meta.env.DEV) (window as unknown as Record<string, unknown>).__fmTwin = { module: mod, ctx, handle }
      } catch (err) {
        console.error(`[twin:${registration.id}] 마운트 실패`, err)
        if (cancelled) return
        destroyCtx?.()
        destroyCtx = null
        host.replaceChildren()
        setPhase({ kind: 'error', message: err instanceof Error ? err.message : String(err) })
      }
    })()

    return () => {
      cancelled = true
      try {
        handle?.dispose()
      } catch (err) {
        console.error(`[twin:${registration.id}] dispose 오류`, err)
      }
      destroyCtx?.()
      handleRef.current = null
      host.replaceChildren()
      if (import.meta.env.DEV) delete (window as unknown as Record<string, unknown>).__fmTwin
    }
  }, [registration, attempt])

  // ── 선택 동기화 (라이브 모니터·기기 매퍼·3D 클릭 → 모듈)
  useEffect(
    () =>
      useFieldMon.subscribe((s, prev) => {
        if (s.selectedDeviceId !== prev.selectedDeviceId) handleRef.current?.focusDevice?.(s.selectedDeviceId)
      }),
    [],
  )

  const runAction = async (a: TwinAction) => {
    if (a.confirm && !window.confirm(a.confirm)) return
    setBusy(a.id)
    try {
      await a.run()
    } catch (err) {
      useToast.getState().push(`${a.label} 실패 — ${err instanceof Error ? err.message : String(err)}`, 'error')
    } finally {
      setBusy(null)
    }
  }

  const title = phase.kind === 'ready' ? phase.module.title : registration.title

  return (
    <div className="flex h-full min-h-0 flex-col gap-2 p-3" data-testid="twin-host" data-twin={registration.id} data-phase={phase.kind}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded border border-fm-line bg-fm-panel">
            <Waypoints size={15} className="text-fm-cyan" />
          </span>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-slate-100">{title}</h1>
            <p className="truncate text-[10px] text-slate-500">{registration.description ?? '디지털 트윈'}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <StandardChips />
          {chips.map((c) => (
            <Chip key={c.id} {...c} />
          ))}
          {issues.length > 0 ? (
            <span data-testid="twin-issues">
              <Chip id="issues" label="점검" value={String(issues.length)} tone="red" title={issues.join('\n')} />
            </span>
          ) : null}
          {actions.length > 0 ? <div className="mx-1 h-5 w-px bg-fm-line" /> : null}
          {actions.map((a) => (
            <button
              key={a.id}
              type="button"
              title={a.title}
              disabled={a.disabled || busy != null}
              onClick={() => void runAction(a)}
              data-testid={`twin-action-${a.id}`}
              className={`rounded border px-2 py-1 text-[10px] transition-colors disabled:opacity-40 ${
                a.tone === 'danger'
                  ? 'border-red-500/40 bg-red-500/10 text-red-300 hover:bg-red-500/20'
                  : 'border-fm-line bg-fm-panel text-slate-300 hover:border-slate-600 hover:text-slate-100'
              }`}
            >
              {busy === a.id ? '…' : a.label}
            </button>
          ))}
          {phase.kind === 'ready' ? (
            <button
              type="button"
              title="카메라 시점 초기화"
              onClick={() => handleRef.current?.resetView?.()}
              className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel px-2 py-1 text-[10px] text-slate-400 hover:border-slate-600 hover:text-slate-200"
            >
              <RotateCcw size={12} /> 시점
            </button>
          ) : null}
        </div>
      </header>

      <section className="fm-panel relative min-h-[340px] flex-1 overflow-hidden">
        {/* 모듈 전용 영역 — React 는 이 안을 건드리지 않는다 */}
        <div ref={hostRef} className="absolute inset-0" data-testid="twin-module-host" />
        {phase.kind === 'loading' ? (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <span className="flex items-center gap-2 rounded border border-fm-line bg-fm-panel px-3 py-2 text-xs text-slate-400">
              <span className="fm-led animate-pulse bg-cyan-400" /> 트윈 불러오는 중…
            </span>
          </div>
        ) : null}
        {phase.kind === 'error' ? (
          <div className="absolute inset-0 flex items-center justify-center p-6">
            <div className="max-w-md rounded border border-red-500/30 bg-fm-panel p-4 text-center">
              <AlertTriangle size={18} className="mx-auto mb-2 text-red-400" />
              <p className="text-sm text-slate-200">트윈을 열지 못했습니다</p>
              <p className="mt-1 font-mono text-[11px] break-all text-slate-500">{phase.message}</p>
              <div className="mt-3 flex justify-center gap-2">
                <button type="button" onClick={() => setAttempt((n) => n + 1)} className="rounded border border-fm-line px-2 py-1 text-[11px] text-slate-300">
                  다시 시도
                </button>
                <button type="button" onClick={onFallback} className="rounded border border-fm-line px-2 py-1 text-[11px] text-slate-300">
                  기기 배치 뷰로
                </button>
              </div>
            </div>
          </div>
        ) : null}
      </section>
    </div>
  )
}

/** 모든 트윈 공통 칩 — 온라인 기기 · 알람 · 데이터 신선도 */
function StandardChips() {
  const devices = useFieldMon((s) => s.devices)
  const status = useFieldMon((s) => s.status)
  const lastMessageAt = useFieldMon((s) => s.lastMessageAt)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [])
  const online = devices.filter((d) => d.online).length
  const alarms = devices.reduce((n, d) => n + d.alarms, 0)
  const age = lastMessageAt == null ? null : Math.max(0, now - lastMessageAt)
  const fresh = status === 'open' && age != null && age < SNAPSHOT_STALE_MS
  return (
    <>
      <Chip id="online" label="온라인" value={`${online}/${devices.length}`} tone={online === devices.length && online > 0 ? 'cyan' : 'amber'} />
      <Chip id="alarms" label="알람" value={String(alarms)} tone={alarms > 0 ? 'red' : 'slate'} />
      <Chip
        id="data"
        label="데이터"
        value={fresh ? `${(age / 1000).toFixed(1)}s` : '끊김'}
        tone={fresh ? 'green' : 'red'}
        title="마지막 텔레메트리 스냅샷 이후 시간 — 끊기면 트윈의 값은 회색·정지로 표시됩니다"
      />
    </>
  )
}

function Chip({ label, value, tone = 'slate', title }: TwinChip) {
  return (
    <span title={title} className={`flex items-center gap-1.5 rounded border px-2 py-1 text-[10px] ${TONE[tone]}`}>
      <span className="tracking-[0.1em] text-slate-500 uppercase">{label}</span>
      <span className="font-mono text-[11px] font-semibold tabular-nums">{value}</span>
    </span>
  )
}
