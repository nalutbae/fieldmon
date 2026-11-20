import type { ReactNode } from 'react'

/**
 * 전 탭 공통 헤더.
 *
 * Tab2(기기·포인트) / Tab3(관계) / Tab4(트윈) / Tab5(설정·DB) 이 모두 같은
 * 헤더 형태를 쓰도록 한 곳에서 정의한다 — 타이틀·부제·상태 칩·액션 슬롯.
 * Tab1(라이브 모니터)만 예외적으로 `StatusBar` 를 쓰므로 이 컴포넌트를 쓰지 않는다.
 */

export type ChipTone = 'cyan' | 'green' | 'red' | 'amber' | 'violet' | 'slate'

export function Chip({
  label,
  value,
  tone = 'slate',
}: {
  label: string
  value: string
  tone?: ChipTone
}) {
  const toneClass = {
    cyan: 'border-cyan-500/30 bg-cyan-500/5 text-cyan-300',
    green: 'border-emerald-500/30 bg-emerald-500/5 text-emerald-300',
    red: 'border-red-500/30 bg-red-500/5 text-red-300',
    amber: 'border-amber-500/30 bg-amber-500/5 text-amber-300',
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

export function TabHeader({
  icon,
  title,
  subtitle,
  chips,
  actions,
}: {
  /** 좌측 아이콘 (탭 정체성) */
  icon: ReactNode
  title: string
  subtitle?: string
  /** 우측 상태 칩들 */
  chips?: ReactNode
  /** 최우측 액션 버튼들 */
  actions?: ReactNode
}) {
  return (
    <header className="fm-panel flex flex-wrap items-center justify-between gap-3 px-3 py-2">
      <div className="flex min-w-0 items-center gap-2.5">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded border border-fm-line bg-fm-panel-2">
          {icon}
        </span>
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold text-slate-100">{title}</h1>
          {subtitle ? <p className="truncate text-[10px] text-slate-500">{subtitle}</p> : null}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {chips}
        {actions}
      </div>
    </header>
  )
}
