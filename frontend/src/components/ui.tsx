import type { ReactNode } from 'react'

/** 상태 LED — 온라인/경보 시각화용 */
export function Led({
  tone,
  pulse = false,
  title,
}: {
  tone: 'green' | 'red' | 'amber' | 'slate' | 'cyan'
  pulse?: boolean
  title?: string
}) {
  const color = {
    green: 'bg-emerald-400 shadow-[0_0_6px] shadow-emerald-400/70',
    red: 'bg-red-500 shadow-[0_0_6px] shadow-red-500/70',
    amber: 'bg-amber-400 shadow-[0_0_6px] shadow-amber-400/70',
    slate: 'bg-slate-600',
    cyan: 'bg-cyan-400 shadow-[0_0_6px] shadow-cyan-400/70',
  }[tone]

  return (
    <span
      title={title}
      className={`fm-led ${color} ${pulse ? 'animate-pulse' : ''}`}
      aria-hidden="true"
    />
  )
}

/** 수치 강조 텍스트 */
export function Stat({
  label,
  value,
  unit,
  tone = 'default',
  icon,
}: {
  label: string
  value: string | number
  unit?: string
  tone?: 'default' | 'green' | 'red' | 'amber' | 'cyan'
  icon?: ReactNode
}) {
  const valueTone = {
    default: 'text-slate-100',
    green: 'text-emerald-300',
    red: 'text-red-400',
    amber: 'text-amber-300',
    cyan: 'text-cyan-300',
  }[tone]

  return (
    <div className="flex min-w-0 flex-col gap-0.5 px-3 py-1.5">
      <span className="fm-label flex items-center gap-1.5">
        {icon}
        {label}
      </span>
      <span className={`fm-value text-base leading-tight font-semibold ${valueTone}`}>
        {value}
        {unit ? <span className="ml-0.5 text-xs font-normal text-slate-500">{unit}</span> : null}
      </span>
    </div>
  )
}

/** 섹션 타이틀 (패널 헤더용) */
export function SectionTitle({
  children,
  right,
}: {
  children: ReactNode
  right?: ReactNode
}) {
  return (
    <div className="fm-panel-header">
      <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
        {children}
      </h2>
      {right}
    </div>
  )
}
