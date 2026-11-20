/**
 * 바이트 파싱·디코딩 유틸 — 백엔드 `backend/app/engine.py` 의 규칙을 그대로 미러링한다.
 *
 * 미러링해야 하는 이유: Tab2 의 "바이트 테스터" 는 백엔드와 동일한 바이트 해석으로
 * 값을 보여줘야 한다. 규칙이 어긋나면 사용자가 테이블에 넣은 값과 화면 표시가 달라져
 * "매퍼가 틀렸다" 는 잘못된 결론을 갖게 된다.
 *
 * 규칙 (engine.py 기준)
 *  - 프레임: 7E | addr(1) | 03 | len(1) | payload[len] | CRC16-LE(2) | 7E
 *  - 모든 정수/실수는 리틀 엔디안
 *  - 실측값 = 디코딩값 × scale
 *  - `byte_index` 는 **페이로드 기준** 오프셋이다 (프레임 전체 기준이 아니다)
 */

import { DATA_TYPE_BYTES } from '../types'
import type { DataType } from '../types'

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

/** 데이터 타입별 값 디코딩 (engine.decode_value 미러). 범위 밖이면 null. */
export function decodeValue(bytes: number[], dataType: string): number | null {
  const need = DATA_TYPE_BYTES[dataType as DataType]
  if (!need || bytes.length < need) return null
  const view = new DataView(new Uint8Array(bytes.slice(0, need)).buffer)
  switch (dataType) {
    case 'UINT8':
      return view.getUint8(0)
    case 'INT8':
      return view.getInt8(0)
    case 'BIT':
      return bytes[0] !== 0 ? 1 : 0
    case 'UINT16':
      return view.getUint16(0, true)
    case 'INT16':
      return view.getInt16(0, true)
    case 'UINT32':
      return view.getUint32(0, true)
    case 'INT32':
      return view.getInt32(0, true)
    case 'FLOAT32':
      return view.getFloat32(0, true)
    default:
      return null
  }
}

/** 프레임 구조 해석 결과. */
export interface FrameLayout {
  ok: boolean
  /** STX · addr · func · len (프레임 선두 4바이트) */
  header: number[]
  slaveAddress: number
  functionCode: number
  payloadLength: number
  /** 페이로드 바이트 (데이터 영역) */
  payload: number[]
  /** 페이로드가 프레임에서 시작하는 인덱스 (항상 4) */
  payloadOffset: number
  /** CRC 2바이트 */
  crc: number[]
  /** 종단 STX */
  trailer: number | null
  /** CRC 검증 결과 */
  crcValid: boolean
  /** 파싱 실패 사유 */
  error: string | null
}

const EMPTY_LAYOUT: FrameLayout = {
  ok: false,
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

/** 프레임을 헤더/페이로드/CRC 로 나눈다. 형식이 깨졌으면 error 를 채운다. */
export function parseFrame(bytes: number[]): FrameLayout {
  if (bytes.length === 0) return { ...EMPTY_LAYOUT, error: '프레임이 비어 있습니다' }
  if (bytes.length < 7) return { ...EMPTY_LAYOUT, error: '프레임이 너무 짧습니다 (최소 7바이트)' }
  const [stx, addr, func, len] = bytes
  if (stx !== FRAME_STX) return { ...EMPTY_LAYOUT, error: 'STX 불일치 (0x7E 아님)' }
  if (func !== FRAME_FUNC_READ) {
    return { ...EMPTY_LAYOUT, error: `기능 코드 불일치 (0x${func.toString(16).toUpperCase()})` }
  }
  const need = 4 + len + 3
  if (bytes.length < need) {
    return { ...EMPTY_LAYOUT, error: `길이 필드(${len})에 비해 프레임이 짧습니다` }
  }
  const payload = bytes.slice(4, 4 + len)
  const crc = bytes.slice(4 + len, 6 + len)
  const trailer = bytes[6 + len]
  const expected = crc16Modbus(bytes.slice(1, 4 + len))
  const actual = crc[0] | (crc[1] << 8)
  return {
    ok: true,
    header: bytes.slice(0, 4),
    slaveAddress: addr,
    functionCode: func,
    payloadLength: len,
    payload,
    payloadOffset: 4,
    crc,
    trailer,
    crcValid: expected === actual,
    error: null,
  }
}
