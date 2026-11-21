import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react'
import { useToast } from '../toastStore'

/**
 * 전역 토스트 호스트.
 *
 * `App` 루트에 한 번만 마운트한다. z-index 는 모달(50)보다 위(60)라서
 * 전환 확인 다이얼로그가 닫힌 뒤에도 결과 토스트가 가려지지 않는다.
 */

const TONE_STYLE = {
  success: {
    icon: CheckCircle2,
    cls: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200',
  },
  error: {
    icon: AlertTriangle,
    cls: 'border-red-500/40 bg-red-500/10 text-red-200',
  },
  info: {
    icon: Info,
    cls: 'border-cyan-500/40 bg-cyan-500/10 text-cyan-200',
  },
} as const

export function ToastHost() {
  const toasts = useToast((s) => s.toasts)
  const dismiss = useToast((s) => s.dismiss)

  if (toasts.length === 0) return null

  return (
    <div
      className="pointer-events-none fixed right-4 bottom-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2"
      role="region"
      aria-label="알림"
    >
      {toasts.map((t) => {
        const tone = TONE_STYLE[t.tone]
        const Icon = tone.icon
        return (
          <div
            key={t.id}
            role="status"
            className={`pointer-events-auto flex items-start gap-2 rounded border px-3 py-2 text-[12px] leading-snug shadow-lg shadow-black/60 backdrop-blur-sm ${tone.cls}`}
          >
            <Icon size={13} className="mt-0.5 shrink-0" />
            <span className="min-w-0 flex-1 break-words">{t.message}</span>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              aria-label="알림 닫기"
              className="shrink-0 rounded p-0.5 opacity-60 transition-opacity hover:opacity-100"
            >
              <X size={12} />
            </button>
          </div>
        )
      })}
    </div>
  )
}
