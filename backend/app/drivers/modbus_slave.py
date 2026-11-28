"""가상 Modbus 슬레이브 — 테스트와 하드웨어 없는 데모용.

메모리 이미지(유닛별 코일/입력/홀딩/입력 레지스터)를 들고 읽기 요청(FC 01~04)에 응답한다.

- ``ModbusSlaveModel.serve_tcp(host, port)`` : Modbus TCP 서버 (게이트웨이처럼 여러 unit 응답)
- ``VirtualRtuPort(model)`` : pyserial ``Serial`` 대역 — RTU 마스터를 실포트 없이 시험한다

실장비 동작을 흉내 내는 옵션
- 등록되지 않은 unit, 또는 ``silent_units`` 에 넣은 unit 은 **응답하지 않는다** (타임아웃 유발)
- 이미지 범위를 넘는 주소는 예외 0x02 (Illegal Data Address)
"""

from __future__ import annotations

import asyncio
import contextlib
import struct

from . import modbus

TABLE_BY_FUNCTION = {
    modbus.FC_READ_COILS: "coils",
    modbus.FC_READ_DISCRETE_INPUTS: "discrete",
    modbus.FC_READ_HOLDING_REGISTERS: "holding",
    modbus.FC_READ_INPUT_REGISTERS: "input",
}


class ModbusSlaveModel:
    def __init__(self) -> None:
        #: unit → table → bytearray (레지스터 테이블은 2바이트/레지스터, 비트 테이블은 1바이트/비트)
        self.units: dict[int, dict[str, bytearray]] = {}
        self.silent_units: set[int] = set()
        self.requests = 0

    # ---------------------------------------------------------- 이미지 쓰기

    def _table(self, unit: int, table: str) -> bytearray:
        return self.units.setdefault(unit, {}).setdefault(table, bytearray())

    def set_bytes(self, unit: int, function: int, start: int, data: bytes) -> None:
        """레지스터 테이블(FC 03/04)의 ``start`` 레지스터부터 원시 바이트를 쓴다."""
        img = self._table(unit, TABLE_BY_FUNCTION[function])
        off = start * 2
        if len(img) < off + len(data):
            img.extend(bytes(off + len(data) - len(img)))
        img[off:off + len(data)] = data

    def set_bits(self, unit: int, function: int, start: int, bits) -> None:
        """비트 테이블(FC 01/02)의 ``start`` 부터 0/1 값을 쓴다."""
        img = self._table(unit, TABLE_BY_FUNCTION[function])
        bits = [1 if b else 0 for b in bits]
        if len(img) < start + len(bits):
            img.extend(bytes(start + len(bits) - len(img)))
        img[start:start + len(bits)] = bytes(bits)

    def set_packed_bits(self, unit: int, function: int, start: int, data: bytes) -> None:
        """FieldMon 페이로드처럼 8비트씩 묶인 바이트열(LSB 먼저)을 비트 테이블에 쓴다."""
        self.set_bits(unit, function, start, [(b >> i) & 1 for b in data for i in range(8)])

    # ---------------------------------------------------------- 요청 처리

    def handle_pdu(self, unit: int, pdu: bytes) -> bytes | None:
        """요청 PDU → 응답 PDU. None 이면 응답하지 않는다."""
        self.requests += 1
        if unit not in self.units or unit in self.silent_units or not pdu:
            return None
        fc = pdu[0]
        if fc not in TABLE_BY_FUNCTION:
            return modbus.build_exception_pdu(fc, 0x01)
        if len(pdu) != 5:
            return modbus.build_exception_pdu(fc, 0x03)
        start, count = struct.unpack(">HH", pdu[1:5])
        if not (1 <= count <= modbus.MAX_COUNT[fc]):
            return modbus.build_exception_pdu(fc, 0x03)
        img = self.units[unit].get(TABLE_BY_FUNCTION[fc], bytearray())
        if fc in modbus.BIT_FUNCTIONS:
            if start + count > len(img):
                return modbus.build_exception_pdu(fc, 0x02)
            bits = img[start:start + count]
            data = bytearray((count + 7) // 8)
            for i, b in enumerate(bits):
                if b:
                    data[i // 8] |= 1 << (i % 8)
            return modbus.build_read_response_pdu(fc, bytes(data))
        end = (start + count) * 2
        if end > len(img):
            return modbus.build_exception_pdu(fc, 0x02)
        return modbus.build_read_response_pdu(fc, bytes(img[start * 2:end]))

    def handle_rtu(self, adu: bytes) -> bytes | None:
        if len(adu) < 4 or modbus.crc16_modbus(adu[:-2]) != struct.unpack("<H", adu[-2:])[0]:
            return None   # CRC 가 틀린 요청에는 응답하지 않는다 (RTU 규격)
        resp = self.handle_pdu(adu[0], adu[1:-2])
        return None if resp is None else modbus.pack_rtu(adu[0], resp)

    # ---------------------------------------------------------- TCP 서버

    async def serve_tcp(self, host: str = "127.0.0.1", port: int = 0) -> asyncio.base_events.Server:
        """Modbus TCP 서버를 연다. ``port=0`` 이면 빈 포트를 고른다 (server.sockets[0] 참고)."""
        return await asyncio.start_server(self._client, host, port)

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                header = await reader.readexactly(modbus.MBAP_LEN)
                txn, proto, length, unit = modbus.parse_mbap(header)
                if proto != 0 or not (2 <= length <= 254):
                    break
                pdu = await reader.readexactly(length - 1)
                resp = self.handle_pdu(unit, pdu)
                if resp is not None:
                    writer.write(modbus.pack_tcp(txn, unit, resp))
                    await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()


class VirtualRtuPort:
    """pyserial ``Serial`` 의 최소 대역. write 한 요청에 슬레이브 모델이 즉시 응답한다."""

    def __init__(self, model: ModbusSlaveModel, chunk: int = 0) -> None:
        self.model = model
        self.chunk = chunk          # >0 이면 read 1회에 최대 chunk 바이트만 돌려준다 (분할 수신 재현)
        self._rx = bytearray()
        self.written: list[bytes] = []
        self.closed = False

    def write(self, data: bytes) -> int:
        self.written.append(bytes(data))
        resp = self.model.handle_rtu(bytes(data))
        if resp:
            self._rx += resp
        return len(data)

    def read(self, n: int) -> bytes:
        if self.chunk:
            n = min(n, self.chunk)
        out = bytes(self._rx[:n])
        del self._rx[:n]
        return out

    def reset_input_buffer(self) -> None:
        self._rx.clear()

    def close(self) -> None:
        self.closed = True
