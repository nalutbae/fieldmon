import { create } from 'zustand'

/**
 * 전역 토스트(알림) 스토어.
 *
 * 데이터셋 전환처럼 "화면 어디서든 알아야 하는 성공/실패" 를 일시적으로
 * 보여줄 때 쓴다. `ToastHost` 가 이 스토어를 구독해 우측 하단에 쌓아 준다.
 */

/** 토스트 종류 — 성공 / 실패 / 정보. */
export type ToastTone = 'success' | 'error' | 'info'

/** 토스트 한 건. */
export interface ToastItem {
  id: number
  tone: ToastTone
  message: string
}

/** 토스트가 화면에 남는 시간(ms). */
const TOAST_TTL_MS = 5000

/** 토스트 id 발급용 카운터 — 모듈 스코프라 렌더와 무관하게 증가한다. */
let seq = 0

export interface ToastState {
  toasts: ToastItem[]
  /** 토스트를 띄운다. 같은 메시지를 다시 띄워도 별개 항목으로 쌓인다. */
  push: (message: string, tone?: ToastTone) => void
  /** 특정 토스트를 즉시 닫는다. */
  dismiss: (id: number) => void
}

export const useToast = create<ToastState>((set) => ({
  toasts: [],

  push: (message, tone = 'success') => {
    seq += 1
    const id = seq
    set((s) => ({ toasts: [...s.toasts, { id, tone, message }] }))
    window.setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }))
    }, TOAST_TTL_MS)
  },

  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}))
