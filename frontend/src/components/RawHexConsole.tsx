import { Ban, Eraser, Filter, Pause, Play, Search } from 'lucide-react'
import { useMemo } from 'react'
import type { Packet } from '../types'
import { PACKET_HISTORY_MAX, useFieldMon } from '../store'
import { SectionTitle } from './ui'

/**
 * Raw Hex 콘솔.
 * 타임스탬프 · 슬레이브 주소 · HEX 프레임 · 파싱 요약을 표 형태로 스트림 출력.
 * 일시정지 / 클리어 / 텍스트 필터 제공.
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

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase()
    if (!q) return packets
    return packets.filter(
      (r) =>
        r.device.toLowerCase().includes(q) ||
        r.hex.toLowerCase().includes(q) ||
        r.summary.toLowerCase().includes(q) ||
        String(r.slave) === q,
    )
  }, [packets, filter])

  const handleClear = () => {
    clearPackets()
  }

  return (
    <section className="fm-panel flex min-h-0 flex-col">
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
                placeholder="기기·HEX·요약 필터"
                aria-label="패킷 필터"
                className="w-40 rounded border border-fm-line bg-fm-panel-2 py-1 pr-2 pl-6 text-[11px] text-slate-200 placeholder:text-slate-600 focus:border-cyan-600 focus:outline-none"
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
          <thead className="sticky top-0 z-10 bg-fm-panel-2">
            <tr className="fm-label">
              <th className="px-3 py-1.5 font-semibold">Timestamp</th>
              <th className="px-2 py-1.5 font-semibold">Addr</th>
              <th className="px-2 py-1.5 font-semibold">Frame (HEX)</th>
              <th className="px-2 py-1.5 font-semibold">Parsed Summary</th>
            </tr>
          </thead>
          <tbody className="font-mono text-[11px]">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={4} className="px-3 py-6 text-center text-slate-600">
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
                  <td className="px-2 py-1 text-cyan-400/90">#{p.slave}</td>
                  <td className="px-2 py-1 text-slate-300">{p.hex}</td>
                  <td className="px-2 py-1 text-slate-400">{p.summary || '—'}</td>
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
}

/** epoch(초) → HH:MM:SS.mmm */
function formatTs(ts: number): string {
  const d = new Date(ts * 1000)
  const pad = (n: number, w = 2) => String(n).padStart(w, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`
}
