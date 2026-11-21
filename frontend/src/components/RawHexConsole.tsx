import {
  Ban,
  Eraser,
  Filter,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  Search,
} from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { createPortal } from 'react-dom'
import type { Packet, PacketValue } from '../types'
import { CONSOLE_FONT_STEPS, PACKET_HISTORY_MAX, useFieldMon } from '../store'
import { SectionTitle } from './ui'

/**
 * Raw Hex 콘솔.
 * 타임스탬프 · 국번 · HEX 프레임 · 파싱 요약 · 해석(전체 측정값) 표 형태로 스트림 출력.
 * 일시정지 / 클리어 / 텍스트 필터 제공.
 * [확대] 버튼으로 전체화면 오버레이로 전환하고, Esc 또는 [복원] 으로 돌아온다.
 *
 * 패킷 누적은 스토어(src/store.ts)가 담당한다. 스냅샷은 최근 30건만 담아오므로
 * 스토어가 중복 제거 후 누적 버퍼로 합쳐 여기에는 최신순 배열이 내려온다.
 */
export function RawHexConsole({ packets }: { packets: Packet[] }) {
  const paused = useFieldMon((s) => s.packetsPaused)
  const setPacketsPaused = useFieldMon((s) => s.setPacketsPaused)
  const clearPackets = useFieldMon((s) => s.clearPackets)
  const filter = useFieldMon((s) => s.consoleFilter)
  const setConsoleFilter = useFieldMon((s) => s.setConsoleFilter)
  const expanded = useFieldMon((s) => s.consoleExpanded)
  const setConsoleExpanded = useFieldMon((s) => s.setConsoleExpanded)
  const fontStep = useFieldMon((s) => s.consoleFontStep)
  const setConsoleFontStep = useFieldMon((s) => s.setConsoleFontStep)

  const fontPx = CONSOLE_FONT_STEPS[fontStep]

  // 확대 상태에서 Esc 로 복귀.
  useEffect(() => {
    if (!expanded) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setConsoleExpanded(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [expanded, setConsoleExpanded])

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase()
    if (!q) return packets
    return packets.filter((p) => matchesFilter(p, q))
  }, [packets, filter])

  const handleClear = () => {
    clearPackets()
  }

  const panel = (
    <section className="fm-panel flex h-full min-h-0 flex-col">
      <SectionTitle
        right={
          <div className="flex items-center gap-1.5">
            {/* 필터 */}
            <div className="relative">
              <Search
                size={12}
                className="pointer-events-none absolute top-1/2 left-2 -translate-y-1/2 text-slate-500"
              />
              <input
                value={filter}
                onChange={(e) => setConsoleFilter(e.target.value)}
                placeholder="국번·기기·HEX·요약·해석 필터"
                aria-label="패킷 필터"
                className="w-44 rounded border border-fm-line bg-fm-panel-2 py-1 pr-2 pl-6 text-[11px] text-slate-200 placeholder:text-slate-600 focus:border-cyan-600 focus:outline-none"
              />
            </div>
            <button
              type="button"
              onClick={() => setPacketsPaused(!paused)}
              className={`flex items-center gap-1 rounded border px-2 py-1 text-[11px] transition-colors ${
                paused
                  ? 'border-amber-600/70 bg-amber-500/10 text-amber-300'
                  : 'border-fm-line bg-fm-panel-2 text-slate-300 hover:border-slate-600'
              }`}
              title={paused ? '스트림 재개' : '스트림 일시정지'}
            >
              {paused ? <Play size={11} /> : <Pause size={11} />}
              {paused ? '재개' : '일시정지'}
            </button>
            <button
              type="button"
              onClick={handleClear}
              className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-red-700 hover:text-red-300"
              title="버퍼 비우기"
            >
              <Eraser size={11} />
              클리어
            </button>

            {/* 폰트 크기 */}
            <div className="flex items-center overflow-hidden rounded border border-fm-line bg-fm-panel-2">
              <button
                type="button"
                onClick={() => setConsoleFontStep((s) => s - 1)}
                disabled={fontStep <= 0}
                className="px-1.5 py-1 font-mono text-[11px] text-slate-300 transition-colors hover:bg-slate-800 hover:text-slate-100 disabled:cursor-not-allowed disabled:text-slate-600"
                title="폰트 크기 축소"
                aria-label="폰트 크기 축소"
              >
                A-
              </button>
              <span className="border-x border-fm-line px-1.5 py-1 font-mono text-[10px] text-slate-500">
                {fontPx}
              </span>
              <button
                type="button"
                onClick={() => setConsoleFontStep((s) => s + 1)}
                disabled={fontStep >= CONSOLE_FONT_STEPS.length - 1}
                className="px-1.5 py-1 font-mono text-[11px] text-slate-300 transition-colors hover:bg-slate-800 hover:text-slate-100 disabled:cursor-not-allowed disabled:text-slate-600"
                title="폰트 크기 확대"
                aria-label="폰트 크기 확대"
              >
                A+
              </button>
            </div>

            {/* 확대 / 복원 */}
            <button
              type="button"
              onClick={() => setConsoleExpanded(!expanded)}
              className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-cyan-600 hover:text-cyan-300"
              title={expanded ? '축소 (Esc)' : '콘솔 확대'}
              aria-label={expanded ? '콘솔 축소' : '콘솔 확대'}
            >
              {expanded ? <Minimize2 size={11} /> : <Maximize2 size={11} />}
              {expanded ? '복원' : '확대'}
            </button>
          </div>
        }
      >
        <span className="flex items-center gap-1.5">
          <span className="fm-led bg-fm-cyan shadow-[0_0_6px] shadow-cyan-400/70" />
          Raw Hex Console
        </span>
      </SectionTitle>

      {/* 콘솔 바디 */}
      <div className="fm-scroll min-h-0 flex-1 overflow-y-auto">
        {paused ? (
          <div className="flex items-center gap-1.5 border-b border-amber-900/40 bg-amber-500/5 px-3 py-1 text-[10px] text-amber-400">
            <Ban size={11} />
            스트림 일시정지됨 — 새 패킷이 누적되지 않습니다
          </div>
        ) : null}

        <table className="w-full border-collapse text-left">
          <thead
            className="sticky top-0 z-10 bg-fm-panel-2"
            style={{ fontSize: `${Math.max(9, fontPx - 1)}px` }}
          >
            <tr className="fm-label">
              <th className="px-3 py-1.5 font-semibold">Timestamp</th>
              <th className="px-2 py-1.5 font-semibold">국번</th>
              <th className="px-2 py-1.5 font-semibold">Frame (HEX)</th>
              <th className="px-2 py-1.5 font-semibold">Parsed Summary</th>
              <th className="px-2 py-1.5 font-semibold">해석</th>
            </tr>
          </thead>
          <tbody className="font-mono" style={{ fontSize: `${fontPx}px` }}>
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-slate-600">
                  <Filter size={16} className="mx-auto mb-1.5" />
                  {packets.length === 0 ? '패킷 수신 대기 중…' : '필터 결과 없음'}
                </td>
              </tr>
            ) : (
              filtered.map((p, i) => (
                <tr
                  key={`${p.ts.toFixed(4)}-${p.slave}-${i}`}
                  className="border-t border-fm-line-soft/70 hover:bg-fm-panel-2/60"
                >
                  <td className="px-3 py-1 whitespace-nowrap text-slate-500">{formatTs(p.ts)}</td>
                  <td
                    className="px-2 py-1 whitespace-nowrap text-cyan-400/90"
                    title={`슬레이브 주소 ${p.slave} (0x${p.slave.toString(16).toUpperCase()})`}
                  >
                    #{p.slave}
                  </td>
                  <td className="px-2 py-1 whitespace-nowrap text-slate-300">{p.hex}</td>
                  <td
                    className={
                      expanded
                        ? 'px-2 py-1 whitespace-normal break-words text-slate-400'
                        : 'max-w-[260px] truncate px-2 py-1 whitespace-nowrap text-slate-400'
                    }
                    title={p.summary}
                  >
                    {p.summary || '—'}
                  </td>
                  <td
                    className={
                      expanded
                        ? 'px-2 py-1 whitespace-normal text-slate-300'
                        : 'max-w-[380px] truncate px-2 py-1 whitespace-nowrap text-slate-300'
                    }
                    title={interpretText(p.values)}
                  >
                    <InterpretedValues values={p.values} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between border-t border-fm-line-soft px-3 py-1 text-[10px] text-slate-600">
        <span>
          {filtered.length} / {packets.length} 행{filter ? ` · 필터 "${filter}"` : ''}
        </span>
        <span className="font-mono">버퍼 {packets.length}/{PACKET_HISTORY_MAX}</span>
      </div>
    </section>
  )

  // 확대 모드 — body 최상단에 포털로 띄워 상위 레이아웃(overflow 등)의 영향을 받지 않는다.
  if (!expanded) return panel
  return createPortal(
    <div
      className="fixed inset-0 z-50 flex bg-black/70 p-3 backdrop-blur-[2px]"
      onClick={() => setConsoleExpanded(false)}
      role="presentation"
    >
      <div
        className="flex min-h-0 w-full flex-col shadow-2xl shadow-black/60"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Raw Hex 콘솔 (확대)"
      >
        {panel}
      </div>
    </div>,
    document.body,
  )
}

/**
 * 해석 열 — 전체 측정값을 "이름 값단위" 나열로 렌더링한다.
 * 예: 토출 압력 12.5bar · 베어링 온도 88.3°C · 모터 전류 34A
 * 알람이 걸린 값은 숫자를 빨간색으로 강조한다.
 */
function InterpretedValues({ values }: { values?: PacketValue[] }) {
  if (!values || values.length === 0) return <span className="text-slate-600">—</span>
  return (
    <>
      {values.map((v, i) => (
        <span key={`${v.name}-${i}`}>
          {i > 0 ? <span className="text-slate-600"> · </span> : null}
          <span className="text-slate-400">{v.name} </span>
          <span className={v.alarm ? 'font-semibold text-red-400' : 'text-slate-200'}>
            {formatMeasured(v.value)}
            {v.unit}
          </span>
        </span>
      ))}
    </>
  )
}

/** 측정값 → 표시 문자열 (12.5 / 34 / 0.125). 소수점 뒤 불필요한 0 을 제거한다. */
function formatMeasured(v: number): string {
  if (!Number.isFinite(v)) return '—'
  return String(Math.round(v * 1000) / 1000)
}

/** 해석 텍스트 (필터 매칭 · title 속성용). */
function interpretText(values?: PacketValue[]): string {
  if (!values || values.length === 0) return ''
  return values
    .map((v) => `${v.name} ${formatMeasured(v.value)}${v.unit}`)
    .join(' · ')
}

/**
 * 필터 판정.
 * - 국번: "3" 또는 "#3" — 슬레이브 주소와 정확히 일치해야 한다.
 *   (부분 일치로 하면 "1" 이 10·11·12번 기기까지 잡아내 의도치 않은 결과가 나온다)
 * - 기기명 · HEX · 요약 · 해석: 부분 일치.
 */
function matchesFilter(p: Packet, q: string): boolean {
  const slaveQuery = q.startsWith('#') ? q.slice(1) : q
  if (/^\d+$/.test(slaveQuery) && String(p.slave) === slaveQuery) return true
  return (
    p.device.toLowerCase().includes(q) ||
    p.hex.toLowerCase().includes(q) ||
    p.summary.toLowerCase().includes(q) ||
    interpretText(p.values).toLowerCase().includes(q)
  )
}

/** epoch(초) → HH:MM:SS.mmm */
function formatTs(ts: number): string {
  const d = new Date(ts * 1000)
  const pad = (n: number, w = 2) => String(n).padStart(w, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`
}
