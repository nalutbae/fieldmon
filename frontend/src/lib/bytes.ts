/**
 * 바이트 파싱·디코딩 유틸 — 백엔드 `backend/app/engine.py` 의 규칙을 그대로 미러링한다.
 *
 * 미러링해야 하는 이유: Tab2 의 "바이트 테스터" 는 백엔드와 동일한 바이트 해석으로
 * 값을 보여줘야 한다. 규칙이 어긋나면 사용자가 테이블에 넣은 값과 화면 표시가 달라져
 * "매퍼가 틀렸다" 는 잘못된 결론을 갖게 된다.
 *
 * 규칙 (engine.py / codec.py 기준)
 *  - 프레임 (세 가지 — parseFrame 이 자동 판별)
 *    · fieldmon   : 7E | addr | 03 | len | payload[len] | CRC16-LE(2) | 7E
 *    · modbus_rtu : addr | fc | byte_count | data[n] | CRC16-LE(2)
 *    · modbus_tcp : txn(2) | proto(2) | len(2) | unit | fc | byte_count | data[n]
 *  - 바이트 순서는 포인트마다 다르다 (ABCD/CDAB/BADC/DCBA, 기본 DCBA = 리틀 엔디언)
 *  - bit_index 가 있으면 정수 값의 해당 비트만 0/1
 *  - 실측값 = 디코딩값 × scale
 *  - `byte_index` 는 **페이로드(데이터 영역) 기준** 오프셋이다 (프레임 전체 기준이 아니다)
 */

import { DATA_TYPE_BYTES } from '../types'
import type { ByteOrder, DataType, Protocol } from '../types'

export const FRAME_STX = 0x7e
export const FRAME_FUNC_READ = 0x03

/** "7E 05 03 06 4C ..." 형태의 HEX 문자열 → 바이트 배열. 파싱 실패 시 빈 배열. */
export function parseHexBytes(hex: string): number[] {
  const cleaned = hex
    .replace(/0[xX]/g, '')
    .replace(/[\s,:_-]/g, '')
  if (cleaned.length === 0 || cleaned.length % 2 !== 0) return []
  if (!/^[0-9a-fA-F]+$/.test(cleaned)) return []
  const out: number[] = []
  for (let i = 0; i < cleaned.length; i += 2) {
    out.push(Number.parseInt(cleaned.slice(i, i + 2), 16))
  }
  return out
}

/** 바이트 배열 → "7E 05 03" 형태 (대문자, 공백 구분). */
export function formatHexBytes(bytes: number[]): string {
  return bytes.map((b) => b.toString(16).toUpperCase().padStart(2, '0')).join(' ')
}

/** CRC16-Modbus (engine.crc16_modbus 미러) */
export function crc16Modbus(bytes: number[]): number {
  let crc = 0xffff
  for (const b of bytes) {
    crc ^= b
    for (let i = 0; i < 8; i++) {
      crc = (crc & 1) === 1 ? (crc >>> 1) ^ 0xa001 : crc >>> 1
    }
  }
  return crc & 0xffff
}

/**
 * 와이어 순서 ↔ 빅 엔디언 순서 인덱스 순열 (codec._PERM 미러).
 * 네 순열 모두 자기 자신이 역함수라 인코딩/디코딩 양방향에 같이 쓴다.
 */
const PERM: Record<number, Record<ByteOrder, number[]>> = {
  4: { ABCD: [0, 1, 2, 3], CDAB: [2, 3, 0, 1], BADC: [1, 0, 3, 2], DCBA: [3, 2, 1, 0] },
  2: { ABCD: [0, 1], CDAB: [0, 1], BADC: [1, 0], DCBA: [1, 0] },
}

/** 와이어 바이트 → 빅 엔디언 바이트 (codec.reorder 미러). */
export function reorder(bytes: number[], order: ByteOrder): number[] {
  const perm = PERM[bytes.length]?.[order]
  return perm ? perm.map((i) => bytes[i]) : [...bytes]
}

/** 프로토콜별 일반적인 바이트 순서 — 바이트 테스터 기본값. */
export function defaultByteOrder(protocol: Protocol | null | undefined): ByteOrder {
  return protocol === 'modbus_rtu' || protocol === 'modbus_tcp' ? 'ABCD' : 'DCBA'
}

/** data_type 에서 쓸 수 있는 최대 bit_index. 비트 추출 불가 타입은 null (codec.max_bit_index 미러). */
export function maxBitIndex(dataType: string): number | null {
  if (dataType === 'FLOAT32') return null
  const len = DATA_TYPE_BYTES[dataType as DataType]
  return len ? len * 8 - 1 : null
}

/**
 * 데이터 타입별 값 디코딩 (engine.decode_value 미러). 범위 밖이면 null.
 *
 * @param byteOrder 와이어 바이트 순서 (기본 DCBA = 리틀 엔디언)
 * @param bitIndex  지정 시 정수 값의 해당 비트(0=LSB)만 0/1
 */
export function decodeValue(
  bytes: number[],
  dataType: string,
  byteOrder: ByteOrder = 'DCBA',
  bitIndex: number | null = null,
): number | null {
  const need = DATA_TYPE_BYTES[dataType as DataType]
  if (!need || bytes.length < need) return null
  const big = reorder(bytes.slice(0, need), byteOrder)
  if (bitIndex != null) {
    const limit = maxBitIndex(dataType)
    if (limit == null || bitIndex < 0 || bitIndex > limit) return null
    const n = big.reduce((acc, b) => acc * 256 + b, 0) // 최대 32비트 — Number 로 정확하다
    return Math.floor(n / 2 ** bitIndex) % 2
  }
  const view = new DataView(new Uint8Array(big).buffer)
  switch (dataType) {
    case 'UINT8':
      return view.getUint8(0)
    case 'INT8':
      return view.getInt8(0)
    case 'BIT':
      return big[0] !== 0 ? 1 : 0
    case 'UINT16':
      return view.getUint16(0, false)
    case 'INT16':
      return view.getInt16(0, false)
    case 'UINT32':
      return view.getUint32(0, false)
    case 'INT32':
      return view.getInt32(0, false)
    case 'FLOAT32':
      return view.getFloat32(0, false)
    default:
      return null
  }
}

/** 프레임 구조 해석 결과. */
export interface FrameLayout {
  ok: boolean
  /** 판별된 프레임 형식 */
  protocol: Protocol | null
  /** 페이로드 앞 헤더 바이트 (fieldmon: STX·addr·func·len / RTU: addr·fc·count / TCP: MBAP·fc·count) */
  header: number[]
  slaveAddress: number
  functionCode: number
  payloadLength: number
  /** 페이로드 바이트 (데이터 영역) */
  payload: number[]
  /** 페이로드가 프레임에서 시작하는 인덱스 (fieldmon 4 / RTU 3 / TCP 9) */
  payloadOffset: number
  /** CRC 2바이트 (Modbus TCP 는 CRC 가 없어 빈 배열) */
  crc: number[]
  /** 종단 STX (fieldmon 전용) */
  trailer: number | null
  /** CRC 검증 결과 (CRC 가 없는 TCP 는 true) */
  crcValid: boolean
  /** 파싱 실패 사유 */
  error: string | null
}

const EMPTY_LAYOUT: FrameLayout = {
  ok: false,
  protocol: null,
  header: [],
  slaveAddress: -1,
  functionCode: -1,
  payloadLength: 0,
  payload: [],
  payloadOffset: 4,
  crc: [],
  trailer: null,
  crcValid: false,
  error: null,
}

/** fieldmon 프레임: 7E | addr | 03 | len | payload | CRC(2) | 7E. 구조가 안 맞으면 null. */
function parseFieldmon(bytes: number[]): FrameLayout | null {
  if (bytes.length < 7 || bytes[0] !== FRAME_STX) return null
  const [, addr, func, len] = bytes
  if (bytes.length !== len + 7 || bytes[bytes.length - 1] !== FRAME_STX) return null
  const crc = bytes.slice(4 + len, 6 + len)
  return {
    ok: true,
    protocol: 'fieldmon',
    header: bytes.slice(0, 4),
    slaveAddress: addr,
    functionCode: func,
    payloadLength: len,
    payload: bytes.slice(4, 4 + len),
    payloadOffset: 4,
    crc,
    trailer: bytes[6 + len],
    crcValid: crc16Modbus(bytes.slice(1, 4 + len)) === (crc[0] | (crc[1] << 8)),
    error: null,
  }
}

/** Modbus RTU 읽기 응답: addr | fc | count | data | CRC(2). */
function parseModbusRtu(bytes: number[]): FrameLayout | null {
  if (bytes.length < 5) return null
  const [addr, fc, count] = bytes
  if (fc < 1 || fc > 4 || bytes.length !== count + 5) return null
  const crc = bytes.slice(3 + count)
  return {
    ok: true,
    protocol: 'modbus_rtu',
    header: bytes.slice(0, 3),
    slaveAddress: addr,
    functionCode: fc,
    payloadLength: count,
    payload: bytes.slice(3, 3 + count),
    payloadOffset: 3,
    crc,
    trailer: null,
    crcValid: crc16Modbus(bytes.slice(0, 3 + count)) === (crc[0] | (crc[1] << 8)),
    error: null,
  }
}

/** Modbus TCP 읽기 응답: MBAP(7) | fc | count | data. CRC 없음. */
function parseModbusTcp(bytes: number[]): FrameLayout | null {
  if (bytes.length < 9) return null
  const proto = (bytes[2] << 8) | bytes[3]
  const length = (bytes[4] << 8) | bytes[5]
  const [unit, fc, count] = [bytes[6], bytes[7], bytes[8]]
  if (proto !== 0 || length !== bytes.length - 6 || fc < 1 || fc > 4 || bytes.length !== count + 9) return null
  return {
    ok: true,
    protocol: 'modbus_tcp',
    header: bytes.slice(0, 9),
    slaveAddress: unit,
    functionCode: fc,
    payloadLength: count,
    payload: bytes.slice(9),
    payloadOffset: 9,
    crc: [],
    trailer: null,
    crcValid: true,
    error: null,
  }
}

/**
 * 프레임을 헤더/페이로드/CRC 로 나눈다. 형식(fieldmon / Modbus RTU / Modbus TCP)은 자동 판별한다.
 *
 * 구조가 맞는 후보 중 CRC 까지 맞는 것을 우선한다 — 예: 슬레이브 126(0x7E)의 RTU 응답이
 * 우연히 fieldmon 구조처럼 보여도 CRC 로 가려낸다. 형식이 깨졌으면 error 를 채운다.
 */
export function parseFrame(bytes: number[]): FrameLayout {
  if (bytes.length === 0) return { ...EMPTY_LAYOUT, error: '프레임이 비어 있습니다' }
  const candidates = [parseFieldmon(bytes), parseModbusRtu(bytes), parseModbusTcp(bytes)].filter(
    (c): c is FrameLayout => c != null,
  )
  const best = candidates.find((c) => c.crcValid) ?? candidates[0]
  if (best) return best
  return {
    ...EMPTY_LAYOUT,
    error: `알 수 없는 프레임 형식 (${bytes.length}B) — FieldMon · Modbus RTU · Modbus TCP 응답이 아닙니다`,
  }
}
