"""Modbus 프로토콜 코덱 — 읽기 요청 생성 / 응답 검증 (RTU · TCP 공용).

지원 기능 코드 (읽기)
--------------------
=====  ======================  ==========  ===================
 FC     이름                    단위        1회 최대 개수
=====  ======================  ==========  ===================
 0x01   Read Coils              비트        2000
 0x02   Read Discrete Inputs    비트        2000
 0x03   Read Holding Registers  16비트 워드  125
 0x04   Read Input Registers    16비트 워드  125
=====  ======================  ==========  ===================

응답의 **데이터 영역**(바이트 카운트 뒤)이 FieldMon 의 "페이로드" 가 된다.
즉 포인트의 ``byte_index`` 는 폴링 시작 주소 기준 오프셋이다.

- 레지스터(FC 03/04): 레지스터 r → byte_index = (r - 시작주소) × 2.
  레지스터 안의 바이트 순서는 Modbus 표준상 빅 엔디언이므로 포인트의
  ``byte_order`` 는 보통 ``ABCD`` (32비트 워드 스왑 장비는 ``CDAB``).
- 비트(FC 01/02): 코일 n → byte_index = (n - 시작주소) // 8, bit_index = (n - 시작주소) % 8.

RTU ADU :  addr | fc | ... | CRC16(LE)
TCP ADU :  txn(2) | proto=0(2) | len(2) | unit(1) | fc | ...      (CRC 없음)

이 모듈은 I/O 를 하지 않는 순수 함수만 담는다 (단위 테스트·슬레이브 시뮬레이터 공용).
"""

from __future__ import annotations

import struct

from ..engine import crc16_modbus

FC_READ_COILS = 0x01
FC_READ_DISCRETE_INPUTS = 0x02
FC_READ_HOLDING_REGISTERS = 0x03
FC_READ_INPUT_REGISTERS = 0x04

READ_FUNCTIONS = (FC_READ_COILS, FC_READ_DISCRETE_INPUTS,
                  FC_READ_HOLDING_REGISTERS, FC_READ_INPUT_REGISTERS)
BIT_FUNCTIONS = (FC_READ_COILS, FC_READ_DISCRETE_INPUTS)

#: 기능 코드별 1회 요청 최대 개수 (Modbus Application Protocol V1.1b3)
MAX_COUNT = {FC_READ_COILS: 2000, FC_READ_DISCRETE_INPUTS: 2000,
             FC_READ_HOLDING_REGISTERS: 125, FC_READ_INPUT_REGISTERS: 125}

FUNCTION_NAMES = {
    FC_READ_COILS: "Read Coils",
    FC_READ_DISCRETE_INPUTS: "Read Discrete Inputs",
    FC_READ_HOLDING_REGISTERS: "Read Holding Registers",
    FC_READ_INPUT_REGISTERS: "Read Input Registers",
}

EXCEPTION_MESSAGES = {
    0x01: "지원하지 않는 기능 코드 (Illegal Function)",
    0x02: "잘못된 데이터 주소 (Illegal Data Address)",
    0x03: "잘못된 데이터 값 (Illegal Data Value)",
    0x04: "슬레이브 장치 오류 (Slave Device Failure)",
    0x05: "처리 중 (Acknowledge)",
    0x06: "슬레이브 사용 중 (Slave Device Busy)",
    0x0A: "게이트웨이 경로 없음 (Gateway Path Unavailable)",
    0x0B: "게이트웨이 대상 무응답 (Gateway Target Failed to Respond)",
}

MBAP_LEN = 7


class ModbusError(Exception):
    """응답 검증 실패. ``exception_code`` 가 있으면 슬레이브가 보낸 Modbus 예외 응답."""

    def __init__(self, message: str, exception_code: int | None = None):
        super().__init__(message)
        self.exception_code = exception_code


def exception_message(code: int) -> str:
    return EXCEPTION_MESSAGES.get(code, f"알 수 없는 예외 코드 0x{code:02X}")


def data_length(function: int, count: int) -> int:
    """정상 응답의 데이터 영역 바이트 수."""
    if function in BIT_FUNCTIONS:
        return (count + 7) // 8
    return count * 2


def validate_request(function: int, start: int, count: int) -> None:
    """요청 파라미터 검증. 잘못되면 ValueError (API 400 메시지로 그대로 쓴다)."""
    if function not in READ_FUNCTIONS:
        raise ValueError(f"지원하지 않는 기능 코드: {function} (사용 가능: 1, 2, 3, 4)")
    if not (0 <= start <= 0xFFFF):
        raise ValueError(f"시작 주소는 0~65535 범위여야 합니다 (요청: {start})")
    limit = MAX_COUNT[function]
    if not (1 <= count <= limit):
        raise ValueError(f"FC{function:02d} 의 개수는 1~{limit} 범위여야 합니다 (요청: {count})")
    if start + count > 0x10000:
        raise ValueError(f"주소 범위가 65535 를 넘습니다 (시작 {start} + 개수 {count})")


def read_pdu(function: int, start: int, count: int) -> bytes:
    validate_request(function, start, count)
    return struct.pack(">BHH", function, start, count)


# ---------------------------------------------------------------- RTU

def build_rtu_request(slave: int, function: int, start: int, count: int) -> bytes:
    body = bytes([slave]) + read_pdu(function, start, count)
    return body + struct.pack("<H", crc16_modbus(body))


def rtu_response_length(function: int, count: int) -> int:
    """정상 응답 ADU 길이: addr + fc + byte_count + data + CRC(2)."""
    return 3 + data_length(function, count) + 2


RTU_EXCEPTION_LENGTH = 5   # addr + (fc|0x80) + code + CRC(2)


def parse_rtu_response(adu: bytes, slave: int, function: int, count: int) -> bytes:
    """RTU 응답 ADU 검증 → 데이터 영역. 실패하면 ModbusError."""
    if len(adu) < RTU_EXCEPTION_LENGTH:
        raise ModbusError(f"응답이 너무 짧습니다 ({len(adu)}B)")
    if crc16_modbus(adu[:-2]) != struct.unpack("<H", adu[-2:])[0]:
        raise ModbusError("CRC 불일치")
    return _parse_pdu_response(adu[0], adu[1:-2], slave, function, count)


# ---------------------------------------------------------------- TCP

def build_tcp_request(transaction: int, unit: int, function: int, start: int, count: int) -> bytes:
    pdu = read_pdu(function, start, count)
    return struct.pack(">HHHB", transaction & 0xFFFF, 0, len(pdu) + 1, unit) + pdu


def parse_mbap(header: bytes) -> tuple[int, int, int, int]:
    """MBAP 헤더 7바이트 → (transaction, protocol, length, unit)."""
    return struct.unpack(">HHHB", header)


def parse_tcp_response(adu: bytes, transaction: int, unit: int, function: int, count: int) -> bytes:
    """TCP 응답 ADU 검증 → 데이터 영역. 실패하면 ModbusError."""
    if len(adu) < MBAP_LEN + 2:
        raise ModbusError(f"응답이 너무 짧습니다 ({len(adu)}B)")
    txn, proto, length, rx_unit = parse_mbap(adu[:MBAP_LEN])
    if txn != (transaction & 0xFFFF):
        raise ModbusError(f"트랜잭션 ID 불일치 (기대 {transaction & 0xFFFF}, 수신 {txn})")
    if proto != 0:
        raise ModbusError(f"프로토콜 ID 가 0 이 아닙니다 ({proto})")
    if length != len(adu) - 6:
        raise ModbusError(f"MBAP 길이 불일치 (헤더 {length}, 실제 {len(adu) - 6})")
    return _parse_pdu_response(rx_unit, adu[MBAP_LEN:], unit, function, count)


# ---------------------------------------------------------------- 공통

def _parse_pdu_response(rx_addr: int, pdu: bytes, slave: int, function: int, count: int) -> bytes:
    if rx_addr != slave:
        raise ModbusError(f"응답 주소 불일치 (기대 {slave}, 수신 {rx_addr})")
    fc = pdu[0]
    if fc == (function | 0x80):
        code = pdu[1] if len(pdu) > 1 else 0
        raise ModbusError(f"Modbus 예외 0x{code:02X}: {exception_message(code)}", code)
    if fc != function:
        raise ModbusError(f"기능 코드 불일치 (기대 {function}, 수신 {fc})")
    if len(pdu) < 2:
        raise ModbusError("바이트 카운트가 없습니다")
    nbytes = pdu[1]
    expected = data_length(function, count)
    if nbytes != expected or len(pdu) != 2 + nbytes:
        raise ModbusError(f"데이터 길이 불일치 (기대 {expected}B, 바이트 카운트 {nbytes}, 실제 {len(pdu) - 2}B)")
    return bytes(pdu[2:])


# ---------------------------------------------------------------- 슬레이브 측 (시뮬레이터·테스트용)

def build_read_response_pdu(function: int, data: bytes) -> bytes:
    return bytes([function, len(data)]) + bytes(data)


def build_exception_pdu(function: int, code: int) -> bytes:
    return bytes([function | 0x80, code])


def pack_rtu(slave: int, pdu: bytes) -> bytes:
    body = bytes([slave]) + pdu
    return body + struct.pack("<H", crc16_modbus(body))


def pack_tcp(transaction: int, unit: int, pdu: bytes) -> bytes:
    return struct.pack(">HHHB", transaction & 0xFFFF, 0, len(pdu) + 1, unit) + pdu
