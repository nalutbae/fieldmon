"""시뮬레이터 엔진 + 패킷 파서 + 관계 평가.

프레임 포맷: 7E | addr(1) | 0x03 | len(1) | data[N] | CRC16(LE, Modbus)(2) | 7E
시뮬레이터는 10대 공장 설비가 주기적으로 응답 프레임을 보내는 상황을 모사한다.
실제 시리얼 수신도 handle_frame() 으로 동일 경로를 탄다.
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import struct
import time
from dataclasses import dataclass

FRAME_STX = 0x7E
FUNC_READ = 0x03


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if (crc & 1) else 0)
    return crc


def build_frame(addr: int, payload: bytes) -> bytes:
    body = bytes([addr, FUNC_READ, len(payload)]) + payload
    crc = crc16_modbus(body)
    return bytes([FRAME_STX]) + body + struct.pack("<H", crc) + bytes([FRAME_STX])


def parse_frame(raw: bytes):
    """returns (addr, payload) or None"""
    if len(raw) < 7 or raw[0] != FRAME_STX or raw[-1] != FRAME_STX:
        return None
    body = raw[1:-1]
    addr, func, length = body[0], body[1], body[2]
    payload = body[3:3 + length]
    crc_expected = struct.unpack("<H", body[3 + length:5 + length])[0]
    if crc16_modbus(body[:3 + length]) != crc_expected:
        return None
    return addr, payload


def decode_value(raw: bytes, data_type: str) -> float:
    data_type = data_type.upper()
    if data_type == "UINT8":
        return struct.unpack("<B", raw)[0]
    if data_type == "INT8":
        return struct.unpack("<b", raw)[0]
    if data_type == "INT16":
        return struct.unpack("<h", raw)[0]
    if data_type == "UINT16":
        return struct.unpack("<H", raw)[0]
    if data_type == "UINT32":
        return struct.unpack("<I", raw)[0]
    if data_type == "INT32":
        return struct.unpack("<i", raw)[0]
    if data_type == "FLOAT32":
        return struct.unpack("<f", raw)[0]
    if data_type == "BIT":
        return float(raw[0] != 0)
    raise ValueError(f"unknown type {data_type}")


def encode_value(value: float, data_type: str, scale: float) -> bytes:
    raw = value / scale if scale else value
    data_type = data_type.upper()
    if data_type == "UINT8":
        return bytes([max(0, min(255, round(raw)))])
    if data_type == "INT8":
        return struct.pack("<b", max(-128, min(127, round(raw))))
    if data_type == "INT16":
        return struct.pack("<h", max(-32768, min(32767, round(raw))))
    if data_type == "UINT16":
        return struct.pack("<H", max(0, min(65535, round(raw))))
    if data_type == "UINT32":
        return struct.pack("<I", max(0, min(4294967295, round(raw))))
    if data_type == "INT32":
        return struct.pack("<i", max(-2147483648, min(2147483647, round(raw))))
    if data_type == "FLOAT32":
        return struct.pack("<f", raw)
    if data_type == "BIT":
        return bytes([1 if raw else 0])
    raise ValueError(f"unknown type {data_type}")


def compare(op: str, value: float, threshold: float) -> bool:
    return {
        ">": value > threshold, "<": value < threshold,
        ">=": value >= threshold, "<=": value <= threshold,
        "==": value == threshold, "!=": value != threshold,
    }.get(op, False)


@dataclass
class Wave:
    """느리게 출렁이는 설비 파라미터 값."""
    base: float
    amp: float
    period: float
    phase: float
    noise: float
    min_v: float = 0.0
    max_v: float = 1e9

    def sample(self, t: float) -> float:
        v = self.base + self.amp * math.sin(2 * math.pi * t / self.period + self.phase)
        v += random.gauss(0, self.noise)
        return max(self.min_v, min(self.max_v, v))


# (slave, point_name) -> Wave 정의 — 공장 설비 데모 시나리오
WAVE_TABLE = {
    (1, "토출 압력"): Wave(12.0, 1.2, 40, 0.0, 0.15, 4, 25),
    (1, "베어링 온도"): Wave(68.0, 12.0, 75, 1.2, 0.8, 20, 110),   # 간헐적 과열
    (1, "모터 전류"): Wave(32.0, 3.0, 25, 0.4, 0.6, 0, 80),
    (2, "팬 RPM"): Wave(880.0, 220.0, 60, 2.0, 12.0, 100, 1500),   # 관계(과열)에 따라 상승 반영
    (2, "진동"): Wave(2.4, 0.9, 35, 0.9, 0.1, 0, 8),
    (3, "토출 압력"): Wave(8.6, 1.1, 50, 0.5, 0.08, 4, 11),
    (3, "토출 온도"): Wave(78.0, 8.0, 90, 2.2, 0.5, 20, 120),
    (4, "컨베이어 속도"): Wave(1.2, 0.15, 45, 0.1, 0.02, 0.3, 2.5),
    (4, "적재 하중"): Wave(55.0, 12.0, 30, 1.1, 1.2, 0, 100),
    (5, "증기 압력"): Wave(0.8, 0.05, 80, 0.7, 0.004, 0.5, 1.1),
    (5, "수위"): Wave(65.0, 4.0, 60, 1.5, 0.3, 25, 95),
    (5, "드럼 온도"): Wave(162.0, 10.0, 70, 0.2, 0.7, 120, 200),    # 간헐적 과열
    (6, "배기 온도"): Wave(26.0, 3.0, 120, 0.9, 0.2, 5, 45),
    (6, "풍량"): Wave(4200.0, 400.0, 55, 1.8, 40.0, 1000, 6500),
    (7, "수전력"): Wave(420000.0, 60000.0, 80, 2.6, 2500.0, 50000, 900000),
    (7, "주파수"): Wave(60.0, 0.08, 200, 0.0, 0.012, 59.3, 60.7),
    (8, "진공도"): Wave(-88.0, 5.0, 40, 1.0, 0.4, -100, -50),
    (8, "사이클 카운트"): Wave(1030.0, 0.0, 99999, 0.0, 0.0, 0, 100000),  # 단조 증가 흉내
    (9, "냉수 입구"): Wave(17.5, 0.8, 90, 0.3, 0.1, 10, 26),
    (9, "냉수 출구"): Wave(7.2, 0.6, 90, 1.4, 0.08, 4, 12),
    (10, "메인 전류"): Wave(280.0, 60.0, 70, 2.1, 3.0, 120, 550),
    (10, "유효 전력"): Wave(180000.0, 30000.0, 70, 1.0, 1200.0, 50000, 350000),
}

# 특별 시나리오: 펌프 베어링 온도가 주기적으로 90°C를 넘도록 강제 (관계 동작 데모)
_SPIKE_EVERY_S = 45.0
_SPIKE_DURATION_S = 12.0


@dataclass
class SimState:
    tick: int = 0


class Simulator:
    """공장 설비 10대의 가상 측정값을 주기적으로 DB 스펙에 맞게 송출."""

    def __init__(self, interval_s: float = 0.45):
        self.interval_s = interval_s
        self.running = False
        self.state = SimState()
        self._task: asyncio.Task | None = None

    def start(self, handler):
        if self.running:
            return
        self.running = True
        self._task = asyncio.create_task(self._loop(handler))

    def stop(self):
        self.running = False
        if self._task:
            self._task.cancel()
            self._task = None

    async def _loop(self, handler):
        while self.running:
            t = time.time()
            self.state.tick += 1
            # 10대를 라운드로빈으로 한 대씩 송출
            slave = (self.state.tick - 1) % 10 + 1
            try:
                await handler(slave, self.sample_device(slave, t))
            except Exception as exc:
                print(f"[simulator] device {slave} 처리 오류: {exc}", flush=True)
            await asyncio.sleep(self.interval_s)

    @staticmethod
    def sample_device(slave: int, t: float) -> dict[str, float]:
        """디바이스의 point name → 측정값 맵 (DB 스펙은 handler가 알고 조립한다)."""
        values: dict[str, float] = {}
        for (s, name), wave in WAVE_TABLE.items():
            if s != slave:
                continue
            v = wave.sample(t)
            # 펌프 베어링: 주기적 과열 스파이크 (관계 데모)
            if (slave, name) == (1, "베어링 온도"):
                phase = t % _SPIKE_EVERY_S
                if phase < _SPIKE_DURATION_S:
                    v = max(v, 88.0 + math.sin(t * 0.8) * 3)
            # 컴프레서 압력도 간헐적으로 경계 초과
            if (slave, name) == (3, "토출 압력"):
                phase = (t + 22) % 60.0
                if phase < 8.0:
                    v = max(v, 9.3 + math.sin(t) * 0.2)
            values[name] = v
        return values
