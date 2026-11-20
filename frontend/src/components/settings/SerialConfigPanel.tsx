import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, Check, RefreshCw, Save, Usb } from 'lucide-react'
import { updateSerialConfig } from '../../store'
import type { SerialConfig } from '../../types'
import { useSettings } from '../../settingsStore'
import { Field, inputCls } from '../Form'

/**
 * 시리얼 통신 설정 폼 (Tab 5 · 좌측).
 *
 * 백엔드 `PUT /api/serial/config` 계약을 그대로 미러링한다.
 * - port: 텍스트 입력 + OS 포트 목록 (조회 버튼으로 갱신)
 * - baudrate / data_bits / parity / stop_bits / frame_timeout_ms
 *
 * 통신 파라미터만 저장한다. 시뮬레이터 플래그는 우측 `SimulatorPanel` 토글이
 * 담당한다 — 한 곳에서만 바꾸는 편이 안전하다.
 *
 * 폼 상태는 "서버 설정 + 사용자 편집분"으로 계산한다(local override 패턴).
 * effect 로 서버 값 → 폼 을 동기화하지 않으므로, 저장 직후 · DB 초기화 직후
 * 등 어떤 순서에서도 폼이 서버 값과 어긋나지 않는다.
 */

/** 통신 속도 후보 — 카드 요구사항에 명시된 값들. */
const BAUD_RATES = [9600, 19200, 38400, 57600, 115200]
const PARITIES = [
  { value: 'N', label: 'None (무검증)' },
  { value: 'E', label: 'Even (짝수)' },
  { value: 'O', label: 'Odd (홀수)' },
]

interface FormState {
  port: string
  baudrate: number
  data_bits: number
  parity: string
  stop_bits: number
  frame_timeout_ms: number
}

const FORM_KEYS = [
  'port',
  'baudrate',
  'data_bits',
  'parity',
  'stop_bits',
  'frame_timeout_ms',
] as const satisfies readonly (keyof FormState)[]

/** 설정이 아직 로드되지 않았을 때의 기본 폼 값. */
const EMPTY_FORM: FormState = {
  port: '',
  baudrate: 115200,
  data_bits: 8,
  parity: 'N',
  stop_bits: 1,
  frame_timeout_ms: 50,
}

/** DB 행 → 폼 상태. */
function toForm(cfg: SerialConfig): FormState {
  return {
    port: cfg.port,
    baudrate: cfg.baudrate,
    data_bits: cfg.data_bits,
    parity: cfg.parity,
    stop_bits: cfg.stop_bits,
    frame_timeout_ms: cfg.frame_timeout_ms,
  }
}

export function SerialConfigPanel() {
  const config = useSettings((s) => s.config)
  const ports = useSettings((s) => s.ports)
  const portsLoading = useSettings((s) => s.portsLoading)
  const setConfig = useSettings((s) => s.setConfig)
  const loadPorts = useSettings((s) => s.loadPorts)

  // 포트 목록은 이 패널이 소유한다 (설정 폼 아래 "감지된 포트" 칩에서 쓴다).
  useEffect(() => {
    void loadPorts()
  }, [loadPorts])

  const serverForm = useMemo(() => (config ? toForm(config) : null), [config])

  // 사용자 편집분 — 서버 값 위에 덮어 씌운다.
  const [overrides, setOverrides] = useState<Partial<FormState>>({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [savedAt, setSavedAt] = useState<string | null>(null)

  const form: FormState = useMemo(
    () => ({ ...(serverForm ?? EMPTY_FORM), ...overrides }),
    [serverForm, overrides],
  )

  /** 서버 값과 다른 필드가 하나라도 있으면 "미저장 변경"으로 본다. */
  const dirty = useMemo(() => {
    if (!serverForm) return false
    return FORM_KEYS.some((k) => form[k] !== serverForm[k])
  }, [form, serverForm])

  const update = useCallback(<K extends keyof FormState>(key: K, value: FormState[K]) => {
    setOverrides((prev) => ({ ...prev, [key]: value }))
    setSavedAt(null)
  }, [])

  /** DB 에 저장하지 않는 설정 값 검증. 백엔드 규칙을 1차로 미러링한다. */
  const validationError = useMemo(() => {
    if (!form.port.trim()) return '포트명을 입력하거나 목록에서 선택하세요.'
    if (form.baudrate < 1200 || form.baudrate > 4000000) return 'baudrate는 1200~4000000 범위여야 합니다.'
    if (form.data_bits !== 7 && form.data_bits !== 8) return 'data_bits는 7 또는 8이어야 합니다.'
    if (!['N', 'E', 'O'].includes(form.parity)) return 'parity는 N/E/O 중 하나여야 합니다.'
    if (form.stop_bits !== 1 && form.stop_bits !== 2) return 'stop_bits는 1 또는 2이어야 합니다.'
    if (!Number.isInteger(form.frame_timeout_ms) || form.frame_timeout_ms < 1) {
      return 'frame timeout은 1ms 이상의 정수여야 합니다.'
    }
    return null
  }, [form])

  const save = useCallback(async () => {
    if (validationError) {
      setError(validationError)
      return
    }
    setSaving(true)
    setError(null)
    try {
      const saved = await updateSerialConfig({
        port: form.port.trim(),
        baudrate: form.baudrate,
        data_bits: form.data_bits,
        parity: form.parity,
        stop_bits: form.stop_bits,
        frame_timeout_ms: form.frame_timeout_ms,
      })
      setConfig(saved)
      // 서버가 authoritative — 편집분을 버려 폼을 서버 값과 일치시킨다.
      setOverrides({})
      setSavedAt(new Date().toLocaleTimeString('ko-KR'))
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }, [form, validationError, setConfig])

  return (
    <section className="fm-panel flex min-h-0 flex-col">
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <Usb size={13} className="text-fm-cyan" />
          Serial Configuration
        </h2>
        <span className="font-mono text-[10px] text-slate-600">
          {config ? `updated ${config.updated_at}` : '—'}
        </span>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
        {error ? (
          <div className="flex items-start gap-1.5 rounded border border-red-900/70 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-300">
            <AlertTriangle size={12} className="mt-0.5 shrink-0" />
            <span className="min-w-0 break-words">{error}</span>
          </div>
        ) : null}

        {/* 포트 */}
        <Field
          label="포트 (Port)"
          required
          hint={
            ports.length > 0
              ? `감지된 포트 ${ports.length}개 — 목록에서 고르거나 직접 입력하세요.`
              : '감지된 포트가 없습니다. 직접 포트 경로를 입력하세요.'
          }
        >
          <div className="flex gap-1.5">
            <input
              type="text"
              value={form.port}
              onChange={(e) => update('port', e.target.value)}
              placeholder="/dev/ttyUSB0"
              spellCheck={false}
              className={`${inputCls} font-mono`}
              aria-label="시리얼 포트명"
            />
            <button
              type="button"
              onClick={() => void loadPorts()}
              disabled={portsLoading}
              title="OS의 시리얼 포트 목록 다시 조회"
              className="flex shrink-0 items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 text-[11px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
            >
              <RefreshCw size={11} className={portsLoading ? 'animate-spin' : ''} />
              조회
            </button>
          </div>
        </Field>

        {/* 감지된 포트 목록 */}
        {ports.length > 0 ? (
          <div className="flex flex-col gap-1">
            <span className="fm-label">감지된 포트</span>
            <div className="flex flex-wrap gap-1">
              {ports.map((p) => (
                <button
                  key={p.device}
                  type="button"
                  onClick={() => update('port', p.device)}
                  title={p.description && p.description !== 'n/a' ? p.description : p.device}
                  className={`rounded border px-2 py-1 font-mono text-[11px] transition-colors ${
                    form.port === p.device
                      ? 'border-cyan-600/70 bg-cyan-500/15 text-cyan-300'
                      : 'border-fm-line bg-fm-panel-2 text-slate-400 hover:border-slate-600 hover:text-slate-200'
                  }`}
                >
                  {p.device}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        {/* 통신 파라미터 */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="속도 (Baudrate)">
            <select
              value={form.baudrate}
              onChange={(e) => update('baudrate', Number(e.target.value))}
              className={inputCls}
              aria-label="baudrate"
            >
              {BAUD_RATES.map((b) => (
                <option key={b} value={b}>
                  {b.toLocaleString()} bps
                </option>
              ))}
            </select>
          </Field>

          <Field label="프레임 타임아웃 (ms)">
            <input
              type="number"
              min={1}
              step={1}
              value={form.frame_timeout_ms}
              onChange={(e) => update('frame_timeout_ms', Number(e.target.value))}
              className={`${inputCls} font-mono`}
              aria-label="프레임 타임아웃"
            />
          </Field>

          <Field label="데이터 비트 (Data bits)">
            <select
              value={form.data_bits}
              onChange={(e) => update('data_bits', Number(e.target.value))}
              className={inputCls}
              aria-label="데이터 비트"
            >
              <option value={8}>8 bit</option>
              <option value={7}>7 bit</option>
            </select>
          </Field>

          <Field label="패리티 (Parity)">
            <select
              value={form.parity}
              onChange={(e) => update('parity', e.target.value)}
              className={inputCls}
              aria-label="패리티"
            >
              {PARITIES.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </Field>

          <Field label="스톱 비트 (Stop bits)">
            <select
              value={form.stop_bits}
              onChange={(e) => update('stop_bits', Number(e.target.value))}
              className={inputCls}
              aria-label="스톱 비트"
            >
              <option value={1}>1 bit</option>
              <option value={2}>2 bit</option>
            </select>
          </Field>
        </div>

        {/* 저장 */}
        <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
          <button
            type="button"
            onClick={() => void save()}
            disabled={saving || !config || !dirty}
            className="flex items-center gap-1.5 rounded bg-cyan-600/80 px-3 py-1.5 text-[12px] font-semibold text-white transition-colors hover:bg-cyan-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Save size={12} />
            {saving ? '저장 중…' : '설정 저장'}
          </button>

          {dirty ? (
            <button
              type="button"
              onClick={() => {
                setOverrides({})
                setError(null)
              }}
              disabled={saving}
              className="rounded border border-fm-line bg-fm-panel-2 px-3 py-1.5 text-[12px] text-slate-300 transition-colors hover:border-slate-600 disabled:opacity-50"
            >
              되돌리기
            </button>
          ) : null}

          {savedAt && !dirty ? (
            <span className="flex items-center gap-1 text-[11px] text-emerald-300">
              <Check size={12} />
              {savedAt} 저장됨
            </span>
          ) : null}
        </div>
      </div>
    </section>
  )
}
