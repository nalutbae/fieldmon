"""데이터셋 공통 타입 · 빌더 · 검증기.

데이터셋 정의는 **JSON 으로 옮기기 쉬운 dict/list 리터럴(raw)** 로 작성하고,
모듈 import 시점에 아래 frozen dataclass 로 정규화한다.

raw 구조
--------
{
  "id": "water",
  "name": "수처리장",
  "description": "...",
  "devices":  [ {slave_address, name, description, pos_x, pos_y, pos_z, mesh_id}, ... ],
  "points":   [ {slave_address, name, byte_index, byte_length, data_type,
                 scale, unit, alarm_min, alarm_max}, ... ],
  "relations":[ {source_slave, source_point, target_slave, target_point,
                 condition_op, threshold, description, color}, ... ],
  "waves":    [ {slave_address, name, base, amp, period, phase, noise,
                 min_v, max_v}, ... ],
  "spikes":   [ {slave_address, name, period, duration, forced, swing}, ... ],
  "tags":     [ {slave_address, point_name, name, unit, ...}, ... ]  # 선택: 샘플 태그
}

작성 편의를 위해 아래 헬퍼(dev/pt/rel/wave/spike)를 쓴다. 반환값은 모두 dict 이므로
직접 JSON 으로 덤프할 수도 있다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..codec import DATA_TYPE_BYTES, DEFAULT_BYTE_ORDER, max_bit_index, normalize_byte_order
from ..wave import Wave

# 파형 정의의 기본 상한 (표시 단위 무한대)
WAVE_MAX_DEFAULT = 1e9


# ------------------------------------------------------------------
# raw 작성 헬퍼
# ------------------------------------------------------------------

def dev(slave: int, name: str, description: str = "",
        x: float = 0.0, y: float = 0.0, z: float = 0.0,
        mesh_id: str = "box", *,
        mb_function: int = 3, mb_start: int = 0, mb_count: int | None = None) -> dict[str, Any]:
    """기기 정의 (좌표는 3D 트윈 배치용, mb_* 는 Modbus 폴링 설정)."""
    return {
        "slave_address": int(slave),
        "name": name,
        "description": description,
        "pos_x": float(x),
        "pos_y": float(y),
        "pos_z": float(z),
        "mesh_id": mesh_id,
        "mb_function": int(mb_function),
        "mb_start": int(mb_start),
        "mb_count": None if mb_count is None else int(mb_count),
    }


def pt(slave: int, name: str, byte_index: int,
       data_type: str = "UINT16", scale: float = 1.0, unit: str = "",
       alarm_min: float | None = None, alarm_max: float | None = None, *,
       byte_order: str = DEFAULT_BYTE_ORDER, bit_index: int | None = None) -> dict[str, Any]:
    """데이터 포인트 정의.

    byte_length 는 data_type 의 자연 길이에서 자동으로 결정된다 (불일치 방지).
    byte_order 기본값 DCBA(리틀 엔디언) — Modbus 장비는 보통 ABCD.
    """
    dt = data_type.upper()
    natural = DATA_TYPE_BYTES.get(dt)
    if natural is None:
        raise ValueError(f"지원하지 않는 data_type: {data_type}")
    return {
        "slave_address": int(slave),
        "name": name,
        "byte_index": int(byte_index),
        "byte_length": natural,
        "data_type": dt,
        "scale": float(scale),
        "unit": unit,
        "alarm_min": alarm_min,
        "alarm_max": alarm_max,
        "byte_order": normalize_byte_order(byte_order),
        "bit_index": bit_index,
    }


def rel(src_slave: int, src_point: str,
        tgt_slave: int, tgt_point: str,
        op: str, threshold: float, description: str,
        color: str = "#22d3ee") -> dict[str, Any]:
    """데이터 관계 정의 (source → target)."""
    return {
        "source_slave": int(src_slave),
        "source_point": src_point,
        "target_slave": int(tgt_slave),
        "target_point": tgt_point,
        "condition_op": op,
        "threshold": float(threshold),
        "description": description,
        "color": color,
    }


def wave(slave: int, name: str, base: float, amp: float, period: float,
         phase: float = 0.0, noise: float = 0.0,
         min_v: float = 0.0, max_v: float = WAVE_MAX_DEFAULT) -> dict[str, Any]:
    """시뮬레이터 파형 정의 (표시 단위 / engineering value)."""
    return {
        "slave_address": int(slave),
        "name": name,
        "base": float(base),
        "amp": float(amp),
        "period": float(period),
        "phase": float(phase),
        "noise": float(noise),
        "min_v": float(min_v),
        "max_v": float(max_v),
    }


def spike(slave: int, name: str, period: float, duration: float,
          forced: float, swing: float) -> dict[str, Any]:
    """주기적 스파이크 시나리오 — 관계가 실제로 발동하도록 값을 밀어 올린다."""
    return {
        "slave_address": int(slave),
        "name": name,
        "period": float(period),
        "duration": float(duration),
        "forced": float(forced),
        "swing": float(swing),
    }



def tag(slave: int | None = None, point: str | None = None, name: str | None = None, *,
        unit: str = "", kind: str = "analog",
        warn_low: float | None = None, warn_high: float | None = None,
        alarm_low: float | None = None, alarm_high: float | None = None,
        deadband: float = 0.0, color: str = "#22d3ee",
        description: str = "",
        expression: str | None = None) -> dict[str, Any]:
    """태그 정의 — 시드용 샘플 태그.

    expression 을 주면 파생(수식) 태그가 된다 (slave/point 불필요).
    아니면 point 는 (slave, 포인트명) 으로 바인딩된다."""
    d: dict[str, Any] = {
        "slave_address": int(slave) if slave is not None else None,
        "point_name": point,
        "name": name or point or "tag",
        "unit": unit,
        "kind": kind,
        "warn_low": warn_low,
        "warn_high": warn_high,
        "alarm_low": alarm_low,
        "alarm_high": alarm_high,
        "deadband": float(deadband),
        "color": color,
        "description": description,
    }
    if expression is not None:
        d["source"] = "expression"
        d["expression"] = expression
    return d

# ------------------------------------------------------------------
# 정규화된 타입
# ------------------------------------------------------------------

@dataclass(frozen=True)
class DeviceSpec:
    slave_address: int
    name: str
    description: str = ""
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0
    mesh_id: str = "box"
    mb_function: int = 3
    mb_start: int = 0
    mb_count: int | None = None


@dataclass(frozen=True)
class PointSpec:
    name: str
    byte_index: int
    byte_length: int
    data_type: str
    scale: float = 1.0
    unit: str = ""
    alarm_min: float | None = None
    alarm_max: float | None = None
    byte_order: str = DEFAULT_BYTE_ORDER
    bit_index: int | None = None


@dataclass(frozen=True)
class RelationSpec:
    source_slave: int
    source_point: str
    target_slave: int
    target_point: str
    condition_op: str
    threshold: float
    description: str = ""
    color: str = "#22d3ee"


@dataclass(frozen=True)
class Dataset:
    """데이터셋 정의 (불변)."""

    id: str
    name: str
    description: str
    devices: tuple[DeviceSpec, ...] = ()
    points: dict[int, tuple[PointSpec, ...]] = field(default_factory=dict)
    relations: tuple[RelationSpec, ...] = ()
    wave_table: dict[tuple[int, str], Wave] = field(default_factory=dict)
    spike_scenarios: tuple[tuple[int, str, float, float, float, float], ...] = ()
    tags: tuple[dict[str, Any], ...] = ()

    # ---------- conveniences ----------

    @property
    def device_count(self) -> int:
        return len(self.devices)

    @property
    def point_count(self) -> int:
        return sum(len(v) for v in self.points.values())

    @property
    def relation_count(self) -> int:
        return len(self.relations)

    def point_keys(self) -> set[tuple[int, str]]:
        """(slave, 포인트명) 집합 — 관계/파형 참조 검증용."""
        return {
            (slave, p.name)
            for slave, pts in self.points.items()
            for p in pts
        }

    def summary(self, current: bool = False) -> dict[str, Any]:
        """API 응답용 요약."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "devices": self.device_count,
            "points": self.point_count,
            "relations": self.relation_count,
            "current": bool(current),
        }


# ------------------------------------------------------------------
# 빌더 · 검증기
# ------------------------------------------------------------------

def build_dataset(raw: dict[str, Any]) -> Dataset:
    """raw dict → Dataset. 정의 모순이 있으면 즉시 ValueError 로 중단한다."""
    devices = tuple(DeviceSpec(**d) for d in raw.get("devices", ()))

    points: dict[int, list[PointSpec]] = {}
    for raw_point in raw.get("points", ()):
        fields = dict(raw_point)
        slave = int(fields.pop("slave_address"))
        points.setdefault(slave, []).append(PointSpec(**fields))

    relations = tuple(RelationSpec(**r) for r in raw.get("relations", ()))

    wave_table: dict[tuple[int, str], Wave] = {}
    for w in raw.get("waves", ()):
        key = (w["slave_address"], w["name"])
        wave_table[key] = Wave(
            base=w["base"], amp=w["amp"], period=w["period"], phase=w["phase"],
            noise=w["noise"], min_v=w["min_v"], max_v=w["max_v"],
        )

    spikes = tuple(
        (s["slave_address"], s["name"], s["period"], s["duration"], s["forced"], s["swing"])
        for s in raw.get("spikes", ())
    )

    ds = Dataset(
        id=raw["id"],
        name=raw["name"],
        description=raw.get("description", ""),
        devices=devices,
        points={k: tuple(v) for k, v in points.items()},
        relations=relations,
        wave_table=wave_table,
        spike_scenarios=spikes,
        tags=tuple(raw.get("tags", ())),
    )
    problems = validate_dataset(ds)
    if problems:
        raise ValueError(
            f"데이터셋 '{ds.id}' 정의 오류:\n  - " + "\n  - ".join(problems)
        )
    return ds


def validate_dataset(ds: Dataset) -> list[str]:
    """정의 모순을 사람이 읽을 수 있는 목록으로 반환한다 (빈 목록 = 정상)."""
    problems: list[str] = []

    slaves = [d.slave_address for d in ds.devices]
    dupes = sorted({s for s in slaves if slaves.count(s) > 1})
    if dupes:
        problems.append(f"중복 슬레이브 주소: {dupes}")

    keys = ds.point_keys()

    for dev in ds.devices:
        pts = ds.points.get(dev.slave_address, ())
        if not pts:
            problems.append(f"slave {dev.slave_address} ({dev.name}) 에 포인트가 없습니다")
        occupied: dict[int, str] = {}
        bits_used: dict[tuple[int, int], str] = {}
        for p in pts:
            natural = DATA_TYPE_BYTES.get(p.data_type.upper())
            if natural is None:
                problems.append(f"slave {dev.slave_address} / {p.name}: 미지원 data_type {p.data_type}")
            elif natural != p.byte_length:
                problems.append(
                    f"slave {dev.slave_address} / {p.name}: byte_length {p.byte_length} != "
                    f"{p.data_type} 의 자연 길이 {natural}"
                )
            try:
                normalize_byte_order(p.byte_order)
            except ValueError:
                problems.append(f"slave {dev.slave_address} / {p.name}: 잘못된 byte_order {p.byte_order}")
            if p.bit_index is not None:
                # 비트 포인트끼리는 같은 바이트를 공유할 수 있다 — (위치, 비트) 단위로 중복 검사
                limit = max_bit_index(p.data_type)
                if limit is None or not (0 <= p.bit_index <= limit):
                    problems.append(f"slave {dev.slave_address} / {p.name}: bit_index {p.bit_index} 범위 오류")
                key = (p.byte_index, p.bit_index)
                if key in bits_used:
                    problems.append(f"slave {dev.slave_address}: 비트 {key} 중복 ({bits_used[key]} / {p.name})")
                bits_used[key] = p.name
                if (dev.slave_address, p.name) not in ds.wave_table:
                    problems.append(f"slave {dev.slave_address} / {p.name}: 파형 정의가 없습니다")
                continue
            for off in range(p.byte_index, p.byte_index + p.byte_length):
                if off in occupied:
                    problems.append(
                        f"slave {dev.slave_address}: 바이트 {off} 중복 "
                        f"({occupied[off]} / {p.name})"
                    )
                occupied[off] = p.name
            if (dev.slave_address, p.name) not in ds.wave_table:
                problems.append(f"slave {dev.slave_address} / {p.name}: 파형 정의가 없습니다")

    for relation in ds.relations:
        if (relation.source_slave, relation.source_point) not in keys:
            problems.append(
                f"관계 '{relation.description}': 소스 포인트 없음 "
                f"(slave {relation.source_slave} / {relation.source_point})"
            )
        if (relation.target_slave, relation.target_point) not in keys:
            problems.append(
                f"관계 '{relation.description}': 대상 포인트 없음 "
                f"(slave {relation.target_slave} / {relation.target_point})"
            )
        if relation.condition_op not in (">", "<", ">=", "<=", "==", "!="):
            problems.append(f"관계 '{relation.description}': 잘못된 연산자 {relation.condition_op}")

    for sp in ds.spike_scenarios:
        if (sp[0], sp[1]) not in keys:
            problems.append(f"스파이크 대상 없음 (slave {sp[0]} / {sp[1]})")
        if sp[3] >= sp[2]:
            problems.append(f"스파이크 지속 시간({sp[3]})이 주기({sp[2]}) 이상입니다")

    return problems
