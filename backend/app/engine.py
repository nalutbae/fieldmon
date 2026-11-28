"""시뮬레이터 엔진 + 패킷 파서 + 관계 평가.

프레임 포맷: 7E | addr(1) | 0x03 | len(1) | data[N] | CRC16(LE, Modbus)(2) | 7E
시뮬레이터는 데이터셋(factory/water/building/blank)에 정의된 설비들이 주기적으로
응답 프레임을 보내는 상황을 모사한다. 실제 시리얼 수신도 handle_frame() 으로
동일 경로를 탄다.

파형/스파이크 정의는 데이터셋별로 주입된다 — Simulator 는 wave_table 과
spike_scenarios 를 인스턴스 속성으로 갖고, 앱이 전환 시 교체한다.
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import struct
import time
from dataclasses import dataclass

from .codec import DATA_TYPE_BYTES, type_byte_length  # noqa: F401 — 하위 호환 재export
from .codec import DEFAULT_BYTE_ORDER, max_bit_index, normalize_byte_order, reorder
from .datasets.factory import SPIKE_SCENARIOS as _SPIKE_SCENARIOS
from .datasets.factory import WAVE_TABLE
from .wave import Wave  # noqa: F401 — 하위 호환 재export

FRAME_STX = 0x7E
FUNC_READ = 0x03
#: len 필드가 1바이트이므로 페이로드는 최대 255바이트 — 포인트는 이 안에 있어야 한다
MAX_PAYLOAD = 255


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


# data_type → (struct 포맷 문자, 정수 하한, 정수 상한). FLOAT32 는 범위 클램프 없음.
_TYPE_FORMATS = {
    "UINT8": ("B", 0, 255),
    "INT8": ("b", -128, 127),
    "INT16": ("h", -32768, 32767),
    "UINT16": ("H", 0, 65535),
    "INT32": ("i", -2147483648, 2147483647),
    "UINT32": ("I", 0, 4294967295),
    "FLOAT32": ("f", None, None),
}


def decode_value(raw: bytes, data_type: str, byte_order: str = DEFAULT_BYTE_ORDER,
                 bit_index: int | None = None) -> float:
    """바이트열 → 원시값. 미지원 타입이나 길이 불일치는 ValueError.

    - ``byte_order`` : 와이어 바이트 순서 (ABCD/CDAB/BADC/DCBA, 기본 DCBA=리틀 엔디언)
    - ``bit_index``  : 지정하면 정수 값의 해당 비트(0=LSB)만 0/1 로 돌려준다
      (상태 워드·코일 읽기). BIT 타입은 bit_index 가 없으면 "바이트 ≠ 0" 이다.
    """
    data_type = data_type.upper()
    need = type_byte_length(data_type)
    if len(raw) < need:
        raise ValueError(f"{data_type}: need {need} bytes, got {len(raw)}")
    big = reorder(bytes(raw[:need]), normalize_byte_order(byte_order))
    if bit_index is not None:
        limit = max_bit_index(data_type)
        if limit is None or not (0 <= bit_index <= limit):
            raise ValueError(f"{data_type}: bit_index {bit_index} 사용 불가")
        return float((int.from_bytes(big, "big") >> bit_index) & 1)
    if data_type == "BIT":
        return float(big[0] != 0)
    fmt = _TYPE_FORMATS.get(data_type)
    if fmt is None:
        raise ValueError(f"unknown type {data_type}")
    return float(struct.unpack(">" + fmt[0], big)[0])


def encode_value(value: float, data_type: str, scale: float,
                 byte_order: str = DEFAULT_BYTE_ORDER) -> bytes:
    """실측값 → 와이어 바이트열 (decode_value 의 역). 정수 범위 밖이면 클램프한다."""
    raw = value / scale if scale else value
    data_type = data_type.upper()
    if data_type == "BIT":
        return bytes([1 if raw else 0])
    fmt = _TYPE_FORMATS.get(data_type)
    if fmt is None:
        raise ValueError(f"unknown type {data_type}")
    code, lo, hi = fmt
    if lo is None:
        big = struct.pack(">" + code, raw)
    else:
        big = struct.pack(">" + code, max(lo, min(hi, round(raw))))
    return reorder(big, normalize_byte_order(byte_order))


def encode_bit(existing: bytes, on: bool, data_type: str, bit_index: int,
               byte_order: str = DEFAULT_BYTE_ORDER) -> bytes:
    """기존 바이트열에서 bit_index 비트만 바꾼 결과 (같은 바이트를 공유하는 다른
    비트 포인트를 덮어쓰지 않도록, 바이트 전체가 아니라 비트 하나만 갱신한다)."""
    order = normalize_byte_order(byte_order)
    big = reorder(bytes(existing), order)
    n = int.from_bytes(big, "big")
    n = n | (1 << bit_index) if on else n & ~(1 << bit_index)
    return reorder(n.to_bytes(len(big), "big"), order)


def assemble_payload(points: list[dict], value_of, on_error=None) -> bytes:
    """포인트 정의대로 값을 인코딩해 페이로드(데이터 영역)를 조립한다.

    내장 시뮬레이터와 가상 Modbus 슬레이브가 함께 쓴다. ``value_of(point) → 실측값``.
    값 전체를 쓰는 포인트를 먼저 쓰고, 비트 포인트(bit_index)는 나중에 해당 비트만
    갱신한다 — 같은 바이트를 공유하는 상태 워드·비트들이 서로를 덮어쓰지 않게.
    포인트 하나의 인코딩 실패는 ``on_error(point, exc)`` 로 알리고 건너뛴다.
    """
    size = max((p["byte_index"] + p["byte_length"] for p in points), default=0)
    payload = bytearray(size)
    for p in sorted(points, key=lambda p: p.get("bit_index") is not None):
        start, end = p["byte_index"], p["byte_index"] + p["byte_length"]
        order = p.get("byte_order") or DEFAULT_BYTE_ORDER
        try:
            v = value_of(p)
            if p.get("bit_index") is not None:
                scale = p.get("scale") or 1.0
                raw = encode_bit(payload[start:end], abs(v / scale) >= 0.5,
                                 p["data_type"], p["bit_index"], order)
            else:
                raw = encode_value(v, p["data_type"], p["scale"], order)
            if len(raw) != p["byte_length"]:
                raise ValueError(f"바이트 길이 불일치: {len(raw)} != {p['byte_length']}")
        except Exception as exc:
            if on_error:
                on_error(p, exc)
            continue
        payload[start:end] = raw
    return bytes(payload)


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


# Wave / WAVE_TABLE / _SPIKE_SCENARIOS 은 app/datasets/factory.py 에서 가져온다.
# (데이터셋 패키지가 정의의 유일한 소스가 되도록 — engine 과 datasets 가 같은 값을 쓴다)
# 하위 호환: engine.WAVE_TABLE, engine._SPIKE_SCENARIOS, engine.Wave 이름은 유지된다.


@dataclass
class SimState:
    tick: int = 0


class Simulator:
    """데이터셋에 정의된 설비들의 가상 측정값을 주기적으로 DB 스펙에 맞게 송출.

    파형(wave_table)과 스파이크(spike_scenarios)는 인스턴스 속성이라서
    데이터셋 전환 시 교체할 수 있다. 기본값은 factory 프로파일이다.
    """

    def __init__(
        self,
        interval_s: float = 0.45,
        wave_table: dict[tuple[int, str], Wave] | None = None,
        spike_scenarios: tuple[tuple[int, str, float, float, float, float], ...] | None = None,
    ):
        self.interval_s = interval_s
        self.running = False
        self.state = SimState()
        self._task: asyncio.Task | None = None
        # 폴링 대상 slave 목록 — 앱이 DB의 기기 목록으로 갱신한다 (기본값은 시드 10대).
        self.slaves: list[int] = list(range(1, 11))
        # 데이터셋별 파형/스파이크 정의 (기본값 = factory).
        self.wave_table = WAVE_TABLE if wave_table is None else wave_table
        self.spike_scenarios = _SPIKE_SCENARIOS if spike_scenarios is None else spike_scenarios

    def use_dataset(self, dataset) -> None:
        """데이터셋을 전환한다 — 파형/스파이크 정의를 함께 교체한다."""
        self.wave_table = dataset.wave_table
        self.spike_scenarios = dataset.spike_scenarios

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
            # 등록된 기기를 라운드로빈으로 한 대씩 송출.
            # 기기가 0대(blank)면 아무것도 방송하지 않고 조용히 대기한다.
            slaves = self.slaves
            if not slaves:
                await asyncio.sleep(self.interval_s)
                continue
            slave = slaves[(self.state.tick - 1) % len(slaves)]
            try:
                await handler(slave, self.sample_device(slave, t))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[simulator] device {slave} 처리 오류: {exc}", flush=True)
            await asyncio.sleep(self.interval_s)

    def sample_device(self, slave: int, t: float) -> dict[str, float]:
        """디바이스의 point name → 측정값 맵 (DB 스펙은 handler가 알고 조립한다)."""
        values: dict[str, float] = {}
        for (s, name), wave in self.wave_table.items():
            if s != slave:
                continue
            values[name] = wave.sample(t)

        # 관계 발동용 스파이크 — 임계값을 확실히 넘어야 링크가 보인다.
        # 데이터셋별로 정의되며, 값은 반드시 기존 값 이상으로 밀어 올린다.
        for s, name, period, duration, forced, swing in self.spike_scenarios:
            if s != slave:
                continue
            phase = t % period
            if phase < duration:
                spike = forced + math.sin(phase * 2.0 * math.pi / max(duration, 0.1)) * swing
                values[name] = max(values.get(name, spike), spike)
        return values
