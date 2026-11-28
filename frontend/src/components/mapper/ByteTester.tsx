import { useMemo, useState } from 'react'
import { AlertTriangle, Binary, Check, ChevronRight, Hash, RefreshCw } from 'lucide-react'
import { BYTE_ORDERS, DATA_TYPES, DATA_TYPE_BYTES, PROTOCOL_LABEL } from '../../types'
import type { ByteOrder, Protocol } from '../../types'
import { useMapper } from '../../mapperStore'
import { decodeValue, defaultByteOrder, formatHexBytes, parseFrame } from '../../lib/bytes'
import { formatNumber } from '../../lib/relations'

/**
 * 바이트 테스터 — 최근 수신 raw hex 를 골라 바이트를 시각화하고,
 * 바이트를 클릭하면 그 위치로 새 datapoint 폼을 프리필한다.
 *
 * 중요: 백엔드의 `byte_index` 는 **페이로드 기준** 오프셋이다
 * (frame 전체가 아니라 헤더와 CRC 를 뺀 데이터 영역 기준).
 * 따라서 헤더/CRC 영역은 클릭 대상이 아니며, 페이로드 바이트만 클릭 가능하다.
 *
 * 프레임 형식(FieldMon / Modbus RTU / Modbus TCP)은 자동 판별하고, 바이트 순서 기본값도
 * 형식을 따른다 (Modbus → ABCD, FieldMon → DCBA). 직접 바꾸면 그 선택이 우선한다.
 */
export function ByteTester({
  deviceId,
  onPrefill,
}: {
  /** 선택된 기기 id — 이 기기의 로그를 목록 앞에 배치 */
  deviceId: number | null
  /** 바이트 클릭 시 호출 — 새 포인트 폼을 해당 오프셋으로 프리필 */
  onPrefill: (prefill: {
    byte_index: number
    byte_length: number
    data_type: string
    byte_order: ByteOrder
    device_id?: number
  }) => void
}) {
  const logs = useMapper((s) => s.logs)
  const loadLogs = useMapper((s) => s.loadLogs)

  const [logId, setLogId] = useState<number | null>(null)
  const [byteIndex, setByteIndex] = useState(0)
  const [dataType, setDataType] = useState('UINT16')
  const [scale, setScale] = useState('1')
  /** 사용자가 고른 바이트 순서 — null 이면 프레임 형식의 기본값을 따른다 */
  const [orderOverride, setOrderOverride] = useState<ByteOrder | null>(null)

  // 선택한 기기의 로그를 앞에 오도록 정렬 (로그 목록은 최신순 고정).
  const ordered = useMemo(() => {
    if (deviceId == null) return logs
    const mine = logs.filter((l) => l.device_id === deviceId)
    const others = logs.filter((l) => l.device_id !== deviceId)
    return [...mine, ...others]
  }, [logs, deviceId])

  // 선택된 로그 — 명시 선택이 없거나 사라졌으면 최신순 첫 항목으로 되돌린다.
  const selected = useMemo(() => {
    const picked = ordered.find((l) => l.id === logId)
    return picked ?? ordered[0] ?? null
  }, [ordered, logId])

  const frame = useMemo(() => {
    if (!selected) return null
    const bytes = selected.raw_hex
      .split(/[\s,]+/)
      .filter(Boolean)
      .map((h) => Number.parseInt(h, 16))
      .filter((n) => Number.isFinite(n))
    if (bytes.length === 0) return null
    return parseFrame(bytes)
  }, [selected])

  const naturalLength = DATA_TYPE_BYTES[dataType] ?? 2
  const byteOrder: ByteOrder = orderOverride ?? defaultByteOrder(frame?.protocol)

  /** 선택 오프셋에서 타입별 원시 디코딩 값 (미러: engine.decode_value). */
  const previews = useMemo(() => {
    if (!frame?.ok) return []
    return DATA_TYPES.map((t) => {
      const len = DATA_TYPE_BYTES[t] ?? 2
      const slice = frame.payload.slice(byteIndex, byteIndex + len)
      const raw = decodeValue(slice, t, byteOrder)
      const s = Number(scale)
      const scaled = raw == null || !Number.isFinite(s) ? null : raw * s
      return {
        type: t,
        length: len,
        raw,
        scaled,
        fits: slice.length === len,
      }
    })
  }, [frame, byteIndex, scale, byteOrder])

  const activePreview = previews.find((p) => p.type === dataType) ?? null

  return (
    <section className="fm-panel flex min-h-0 flex-col">
      {/* 헤더 */}
      <div className="fm-panel-header">
        <h2 className="flex items-center gap-2 text-xs font-semibold tracking-[0.12em] text-slate-400 uppercase">
          <Binary size={13} className="text-cyan-400" />
          바이트 테스터
        </h2>
        <div className="flex items-center gap-1.5">
          <select
            value={selected?.id ?? ''}
            onChange={(e) => {
              setLogId(e.target.value === '' ? null : Number(e.target.value))
              setByteIndex(0)
            }}
            className="max-w-[280px] rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 focus:border-cyan-600 focus:outline-none"
            aria-label="수신 로그 선택"
          >
            {ordered.length === 0 ? <option value="">로그 없음</option> : null}
            {ordered.map((l) => (
              <option key={l.id} value={l.id}>
                #{l.device_name ?? l.device_id ?? '?'} · {l.ts} · {l.raw_hex.slice(0, 22)}…
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void loadLogs()}
            className="flex items-center gap-1 rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 transition-colors hover:border-slate-600"
            title="최근 로그 다시 불러오기"
          >
            <RefreshCw size={11} />
            새로고침
          </button>
        </div>
      </div>

      {/* 바디 */}
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {!selected ? (
          <div className="py-6 text-center text-[11px] text-slate-600">
            수신된 로그가 없습니다 — 시뮬레이터를 켜면 채워집니다
          </div>
        ) : !frame || !frame.ok ? (
          <div className="flex items-center gap-1.5 rounded border border-amber-900/60 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-300">
            <AlertTriangle size={12} />
            프레임 해석 실패 — {frame?.error ?? '형식 오류'}
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            {/* 프레임 구조 */}
            <div>
              <div className="mb-1.5 flex flex-wrap items-center gap-2">
                <span className="fm-label">프레임 구조</span>
                {frame.protocol ? (
                  <span className="rounded border border-fm-line bg-fm-panel-2 px-1.5 py-0.5 text-[9px] text-slate-300">
                    {PROTOCOL_LABEL[frame.protocol]}
                  </span>
                ) : null}
                <span className="font-mono text-[10px] text-slate-600">
                  {frame.protocol === 'modbus_tcp' ? 'unit' : '슬레이브'} #{frame.slaveAddress} · FC
                  {String(frame.functionCode).padStart(2, '0')} · 페이로드 {frame.payloadLength}B
                </span>
                {frame.crc.length > 0 ? (
                  <span
                    className={`rounded border px-1.5 py-0.5 font-mono text-[9px] ${
                      frame.crcValid
                        ? 'border-emerald-900/60 bg-emerald-500/10 text-emerald-300'
                        : 'border-red-900/70 bg-red-500/10 text-red-300'
                    }`}
                  >
                    CRC {frame.crcValid ? 'OK' : 'MISMATCH'}
                  </span>
                ) : (
                  <span className="font-mono text-[9px] text-slate-600">CRC 없음 (TCP)</span>
                )}
              </div>

              <FrameStrip frame={frame} byteIndex={byteIndex} onSelect={setByteIndex} />
            </div>

            {/* 타입별 미리보기 */}
            <div>
              <div className="mb-1.5 flex flex-wrap items-center gap-2">
                <span className="fm-label">타입별 미리보기</span>
                <select
                  value={dataType}
                  onChange={(e) => setDataType(e.target.value)}
                  className="rounded border border-fm-line bg-fm-panel-2 px-2 py-1 text-[11px] text-slate-300 focus:border-cyan-600 focus:outline-none"
                  aria-label="미리보기 데이터 타입"
                >
                  {DATA_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t} ({DATA_TYPE_BYTES[t]}B)
                    </option>
                  ))}
                </select>
                <select
                  value={byteOrder}
                  onChange={(e) => setOrderOverride(e.target.value as ByteOrder)}
                  className="rounded border border-fm-line bg-fm-panel-2 px-2 py-1 font-mono text-[11px] text-slate-300 focus:border-cyan-600 focus:outline-none"
                  aria-label="바이트 순서"
                  title="바이트 순서 — Modbus 표준 ABCD, 워드 스왑 CDAB, FieldMon 기본 DCBA"
                >
                  {BYTE_ORDERS.map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </select>
                <label className="flex items-center gap-1 text-[10px] text-slate-500">
                  스케일
                  <input
                    type="number"
                    step="any"
                    value={scale}
                    onChange={(e) => setScale(e.target.value)}
                    className="w-16 rounded border border-fm-line bg-fm-panel-2 px-1.5 py-0.5 font-mono text-[10px] text-slate-200 focus:border-cyan-600 focus:outline-none"
                  />
                </label>
                <span className="font-mono text-[10px] text-slate-600">
                  시작 바이트 <span className="text-cyan-300">{byteIndex}</span> · 길이{' '}
                  <span className="text-cyan-300">{naturalLength}</span>
                </span>
              </div>

              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="fm-label">
                    <th className="px-2 py-1 font-semibold">타입</th>
                    <th className="px-2 py-1 font-semibold">바이트</th>
                    <th className="px-2 py-1 font-semibold">원시값</th>
                    <th className="px-2 py-1 font-semibold">스케일 적용</th>
                  </tr>
                </thead>
                <tbody className="font-mono text-[11px]">
                  {previews.map((p) => (
                    <tr
                      key={p.type}
                      className={`border-t border-fm-line-soft/60 ${
                        p.type === dataType ? 'bg-cyan-500/10 text-cyan-200' : 'text-slate-400'
                      }`}
                    >
                      <td className="px-2 py-1">
                        <button
                          type="button"
                          onClick={() => setDataType(p.type)}
                          className="flex items-center gap-1 hover:text-cyan-300"
                        >
                          {p.type === dataType ? <Check size={10} className="text-cyan-400" /> : null}
                          {p.type}
                        </button>
                      </td>
                      <td className="px-2 py-1">
                        {p.fits ? `${p.length}B` : <span className="text-amber-400">범위 초과</span>}
                      </td>
                      <td className="px-2 py-1">
                        {p.raw == null ? '—' : formatNumber(Number(p.raw.toFixed(4)))}
                      </td>
                      <td className="px-2 py-1">
                        {p.scaled == null ? '—' : formatNumber(Number(p.scaled.toFixed(4)))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* 프리필 액션 */}
            <div className="flex items-center justify-between gap-3 rounded border border-fm-line bg-fm-panel-2 px-2.5 py-2">
              <div className="min-w-0 text-[11px] text-slate-400">
                <span className="font-mono text-cyan-300">
                  byte_index {byteIndex} · {dataType} · {naturalLength}B{naturalLength > 1 ? ` · ${byteOrder}` : ''}
                </span>
                <span className="ml-2 text-slate-500">
                  {activePreview?.raw != null
                    ? `미리보기 ${formatNumber(Number(activePreview.raw.toFixed(4)))}`
                    : '이 위치에는 해당 타입으로 읽을 값이 없습니다'}
                </span>
              </div>
              <button
                type="button"
                disabled={deviceId == null}
                onClick={() =>
                  onPrefill({
                    byte_index: byteIndex,
                    byte_length: naturalLength,
                    data_type: dataType,
                    byte_order: byteOrder,
                    device_id: deviceId ?? undefined,
                  })
                }
                className="flex shrink-0 items-center gap-1 rounded border border-cyan-600/60 bg-cyan-500/10 px-2.5 py-1 text-[11px] text-cyan-300 transition-colors hover:bg-cyan-500/20 disabled:cursor-not-allowed disabled:opacity-40"
                title={
                  deviceId == null ? '먼저 기기를 선택하세요' : '이 바이트 위치로 새 데이터 포인트 폼을 엽니다'
                }
              >
                <Hash size={11} />
                이 위치로 포인트 추가
                <ChevronRight size={11} />
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}

/**
 * 프레임 바이트 시각화 — 헤더 / 페이로드 / CRC / 종단으로 구분한다.
 * 페이로드 바이트만 클릭 가능 (클릭 = byte_index 지정).
 */
function FrameStrip({
  frame,
  byteIndex,
  onSelect,
}: {
  frame: NonNullable<ReturnType<typeof parseFrame>>
  byteIndex: number
  onSelect: (index: number) => void
}) {
  const payloadEnd = frame.payloadOffset + frame.payloadLength

  return (
    <div className="flex flex-col gap-1.5">
      {/* 헤더 */}
      <div className="flex items-start gap-2">
        <span className="fm-label w-14 shrink-0 pt-1 text-right">헤더</span>
        <div className="flex flex-wrap gap-1">
          {frame.header.map((b, i) => (
            <ByteCell key={`h${i}`} value={b} muted title={`프레임 오프셋 ${i} (${HEADER_FIELDS[frame.protocol ?? 'fieldmon']})`} />
          ))}
        </div>
      </div>

      {/* 페이로드 */}
      <div className="flex items-start gap-2">
        <span className="fm-label w-14 shrink-0 pt-1 text-right">페이로드</span>
        <div className="flex flex-wrap gap-1">
          {frame.payload.map((b, i) => (
            <button
              key={`p${i}`}
              type="button"
              onClick={() => onSelect(i)}
              title={`시작 바이트 ${i} (프레임 오프셋 ${frame.payloadOffset + i})`}
              className={`flex h-9 w-9 flex-col items-center justify-center rounded border font-mono text-[11px] transition-colors ${
                i === byteIndex
                  ? 'border-cyan-500 bg-cyan-500/20 text-cyan-200'
                  : 'border-fm-line bg-fm-panel-2 text-slate-300 hover:border-cyan-700 hover:bg-cyan-500/10'
              }`}
            >
              <span>{b.toString(16).toUpperCase().padStart(2, '0')}</span>
              <span className={`text-[8px] ${i === byteIndex ? 'text-cyan-400' : 'text-slate-600'}`}>{i}</span>
            </button>
          ))}
        </div>
      </div>

      {/* CRC + 종단 */}
      <div className="flex items-start gap-2">
        <span className="fm-label w-14 shrink-0 pt-1 text-right">
          {frame.trailer != null ? 'CRC·종단' : frame.crc.length > 0 ? 'CRC' : '—'}
        </span>
        <div className="flex flex-wrap gap-1">
          {frame.crc.map((b, i) => (
            <ByteCell key={`c${i}`} value={b} muted title={`CRC 바이트 ${i}`} />
          ))}
          {frame.trailer != null ? <ByteCell value={frame.trailer} muted title="종단 STX" /> : null}
        </div>
        <span className="pt-1 font-mono text-[9px] text-slate-600">
          페이로드 = 프레임 오프셋 {frame.payloadOffset}~{payloadEnd - 1}
        </span>
      </div>

      <div className="font-mono text-[10px] text-slate-600">
        전체 프레임:{' '}
        {formatHexBytes([
          ...frame.header,
          ...frame.payload,
          ...frame.crc,
          ...(frame.trailer != null ? [frame.trailer] : []),
        ])}
      </div>
    </div>
  )
}

/** 프레임 형식별 헤더 구성 (툴팁 표시용). */
const HEADER_FIELDS: Record<Protocol, string> = {
  fieldmon: 'STX/주소/기능코드/길이',
  modbus_rtu: '주소/기능코드/바이트 수',
  modbus_tcp: 'MBAP 트랜잭션·프로토콜·길이·unit / 기능코드 / 바이트 수',
}

function ByteCell({ value, muted = false, title }: { value: number; muted?: boolean; title?: string }) {
  return (
    <span
      title={title}
      className={`flex h-9 w-9 items-center justify-center rounded border font-mono text-[11px] ${
        muted
          ? 'border-fm-line-soft bg-fm-panel/60 text-slate-600'
          : 'border-fm-line bg-fm-panel-2 text-slate-300'
      }`}
    >
      {value.toString(16).toUpperCase().padStart(2, '0')}
    </span>
  )
}
