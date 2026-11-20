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

# 데이터 타입별 자연 바이트 길이.
# 포인트 정의 검증(API 400 처리)과 디코딩 가드 양쪽에서 함께 사용한다.
DATA_TYPE_BYTES = {
    "INT8": 1, "UINT8": 1, "BIT": 1,
    "INT16": 2, "UINT16": 2,
    "INT32": 4, "UINT32": 4, "FLOAT32": 4,
}


def type_byte_length(data_type: str) -> int:
    """지원 데이터 타입의 자연 바이트 길이. 미지원 타입은 ValueError."""
    try:
        return DATA_TYPE_BYTES[data_type.upper()]
    except KeyError:
        raise ValueError(f"unknown type {data_type}")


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


def parse_frame(raw: bytes) -> tuple[int, bytes] | None:
    """(addr, payload) 또는 None. 형식이 깨졌거나 CRC가 다르면 None.

    길이 필드가 실제 바이트열과 어긋나면 None을 돌려준다 — 예외를 그대로 올리면
    수신 경로 전체가 죽기 때문이다 (프레임 1개가 전체 스트림을 중단시키는 사고 방지).
    """
    if len(raw) < 7 or raw[0] != FRAME_STX or raw[-1] != FRAME_STX:
        return None
    body = raw[1:-1]
    if len(body) < 5:
        return None
    addr, func, length = body[0], body[1], body[2]
    # body = addr | func | len | payload[len] | crc[2]
    if len(body) != 3 + length + 2:
        return None
    payload = body[3:3 + length]
    try:
        crc_expected = struct.unpack("<H", body[3 + length:5 + length])[0]
    except struct.error:
        return None
    if crc16_modbus(body[:3 + length]) != crc_expected:
        return None
    return addr, payload


def decode_value(raw: bytes, data_type: str) -> float:
    """바이트열 → 실측값. 미지원 타입이나 길이 불일치는 ValueError."""
    data_type = data_type.upper()
    need = type_byte_length(data_type)
    if len(raw) < need:
        raise ValueError(f"{data_type}: need {need} bytes, got {len(raw)}")
    if data_type == "UINT8":
        return float(struct.unpack("<B", raw)[0])
    if data_type == "INT8":
        return float(struct.unpack("<b", raw)[0])
    if data_type == "INT16":
        return float(struct.unpack("<h", raw)[0])
    if data_type == "UINT16":
        return float(struct.unpack("<H", raw)[0])
    if data_type == "UINT32":
        return float(struct.unpack("<I", raw)[0])
    if data_type == "INT32":
        return float(struct.unpack("<i", raw)[0])
    if data_type == "FLOAT32":
        return float(struct.unpack("<f", raw)[0])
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


# ------------------------------------------------------------------
# 관계 활성 판정 히스테리시스
# ------------------------------------------------------------------
# 시뮬레이터 값이 임계값 근처를 오가면 조건이 매 스냅샷(0.3초)마다 참/거짓을
# 번갈아 가리켜 관계 링크가 깜빡인다. 한 번 켜진 관계는 "해제 임계값"까지
# 값이 물러나야 꺼지도록 dead-band(스미트 트리거)를 둔다.
RELATION_MARGIN_RATIO = 0.03   # 임계값 대비 해제 마진 비율 (3%)
RELATION_MARGIN_MIN = 0.5      # 마진의 절대 하한 (작은 임계값 보호)


def relation_margin(threshold: float) -> float:
    """해제 마진 크기 — 임계값이 클수록 비율만큼, 작으면 최소값만큼."""
    return max(abs(threshold) * RELATION_MARGIN_RATIO, RELATION_MARGIN_MIN)


def compare_hysteresis(op: str, value: float, threshold: float, was_active: bool) -> bool:
    """히스테리시스 적용 조건 판정.

    was_active=False → 활성 임계값으로 즉시 켜진다.
    was_active=True  → 해제 임계값(활성 임계값에서 마진만큼 떨어진 곳)까지
                       값이 물러나야 꺼진다.

    "==" 는 값이 임계값 근처(마진 이내)에 있으면 "켜짐" 으로 유지한다.
    """
    if not was_active:
        return compare(op, value, threshold)

    margin = relation_margin(threshold)
    if op == ">":
        return value > threshold - margin
    if op == ">=":
        return value >= threshold - margin
    if op == "<":
        return value < threshold + margin
    if op == "<=":
        return value <= threshold + margin
    if op == "==":
        return abs(value - threshold) <= margin
    # "!=" 는 기본값이 이미 "값이 다르면 켜짐" 이라 마진이 필요 없다.
    return compare(op, value, threshold)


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
#
# Wave 값은 "표시 단위"(engineering value)다. scale 이 붙는 데이터 포인트는
# value / scale 로 바이트에 담고(value/scale), 수신 시 * scale 로 되돌린다.
# FLOAT32 + scale=0.001 포인트는 1000배 조심해야 한다 (raw 420000 ↔ 420 kW).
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
    # scale=0.001 → 표시 단위(kW)로 적는다 (raw 420000 ↔ 420 kW)
    (7, "수전력"): Wave(420.0, 60.0, 80, 2.6, 2.5, 50, 900),
    (7, "주파수"): Wave(60.0, 0.08, 200, 0.0, 0.012, 59.3, 60.7),
    (8, "진공도"): Wave(-88.0, 5.0, 40, 1.0, 0.4, -100, -50),
    (8, "사이클 카운트"): Wave(1030.0, 0.0, 99999, 0.0, 0.0, 0, 100000),  # 단조 증가 흉내
    (9, "냉수 입구"): Wave(17.5, 0.8, 90, 0.3, 0.1, 10, 26),
    (9, "냉수 출구"): Wave(7.2, 0.6, 90, 1.4, 0.08, 4, 12),
    (10, "메인 전류"): Wave(280.0, 60.0, 70, 2.1, 3.0, 120, 550),
    # scale=0.001 → 표시 단위(kW)로 적는다 (raw 180000 ↔ 180 kW)
    (10, "유효 전력"): Wave(180.0, 30.0, 70, 1.0, 1.2, 50, 350),
}

# 특별 시나리오: 펌프 베어링 온도가 주기적으로 90°C를 넘도록 강제 (관계 동작 데모)
_SPIKE_EVERY_S = 45.0
_SPIKE_DURATION_S = 12.0

# 시드 관계 4개가 모두 실제로 발동하도록 하는 주기적 스파이크 시나리오.
# (기기, 포인트, 주기 초, 지속 초, 강제 값, 진폭)
#
# - 드럼 온도 > 175  → 관계 #3 (보일러 과열 → 펌프 가압)
# - 메인 전류 > 420  → 관계 #4 (배전반 과부하 → 발전기 부하)
_SPIKE_SCENARIOS = [
    (5, "드럼 온도", 70.0, 14.0, 182.0, 6.0),
    (10, "메인 전류", 55.0, 12.0, 445.0, 25.0),
]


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
        # 폴링 대상 slave 목록 — 앱이 DB의 기기 목록으로 갱신한다 (기본값은 시드 10대).
        self.slaves: list[int] = list(range(1, 11))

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
            # 등록된 기기를 라운드로빈으로 한 대씩 송출
            slaves = self.slaves or list(range(1, 11))
            slave = slaves[(self.state.tick - 1) % len(slaves)]
            try:
                await handler(slave, self.sample_device(slave, t))
            except asyncio.CancelledError:
                raise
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

        # 시드 관계 #3/#4 전용 스파이크 — 임계값을 확실히 넘어야 링크가 보인다
        for s, name, period, duration, forced, swing in _SPIKE_SCENARIOS:
            if s != slave:
                continue
            phase = t % period
            if phase < duration:
                spike = forced + math.sin(phase * 2.0 * math.pi / max(duration, 0.1)) * swing
                values[name] = max(values.get(name, spike), spike)
        return values
