import type { ReactNode } from 'react'

/** 입력 컨트롤 공통 클래스 (fm-panel-2 배경 + fm-line 테두리). */
export const inputCls =
  'w-full rounded border border-fm-line bg-fm-panel-2 px-2 py-1.5 text-[12px] text-slate-200 ' +
  'placeholder:text-slate-600 focus:border-cyan-600 focus:outline-none disabled:opacity-50'

/** 라벨 + 컨트롤 + 힌트/에러를 감싸는 필드 레이아웃. */
export function Field({
  label,
  children,
  hint,
  error,
  required,
}: {
  label: string
  children: ReactNode
  hint?: string
  error?: string | null
  required?: boolean
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="fm-label">
        {label}
        {required ? <span className="ml-0.5 text-red-400">*</span> : null}
      </span>
      {children}
      {error ? (
        <span className="text-[10px] text-red-400">{error}</span>
      ) : hint ? (
        <span className="text-[10px] text-slate-600">{hint}</span>
      ) : null}
    </label>
  )
}

/** 폼 안에 넣는 보조 텍스트. */
export function FormHint({ children }: { children: ReactNode }) {
  return <p className="text-[10px] leading-relaxed text-slate-600">{children}</p>
}

/** 저장/취소 버튼. */
export function FormActions({
  onCancel,
  onSubmit,
  submitLabel = '저장',
  busy = false,
  danger = false,
}: {
  onCancel: () => void
  onSubmit: () => void
  submitLabel?: string
  busy?: boolean
  danger?: boolean
}) {
  return (
    <>
      <button
        type="button"
        onClick={onCancel}
        disabled={busy}
        className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
      >
        취소
      </button>
      <button
        type="button"
        onClick={onSubmit}
        disabled={busy}
        className={`rounded px-3 py-1.5 text-[12px] font-semibold transition-colors disabled:opacity-50 ${
          danger
            ? 'bg-red-600/80 text-white hover:bg-red-500'
            : 'bg-cyan-600/80 text-white hover:bg-cyan-500'
        }`}
      >
        {busy ? '저장 중…' : submitLabel}
      </button>
    </>
  )
}
