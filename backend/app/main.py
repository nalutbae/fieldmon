"""FieldMon — 산업용 필드버스(RS-485/RS-232/EtherCAT) 모니터링 프레임워크."""

import asyncio
import json
import math
import os
import shutil
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import aiosqlite
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import db as dbmod
from . import datasets as datasets_mod
from . import engine
from . import metrics
from . import alarms as alarms_mod
from . import tags as tags_mod
from .serial_reader import SerialReader

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("FIELDMON_DATA_DIR", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "fieldmon.db"

# 최초 부팅 시 심을 데이터셋 프로파일 (env override).
# 예) FIELDMON_SEED_DATASET=water uvicorn app.main:app
SEED_DATASET = (os.environ.get("FIELDMON_SEED_DATASET") or datasets_mod.DEFAULT_DATASET_ID).strip()

# 기기가 마지막 패킷을 보인 뒤 "오프라인"으로 판정하는 유예 시간.
# 시뮬레이터는 등록 기기를 라운드로빈(0.45초/대)으로 돌리므로 동일 기기의
# 재보고 주기는 기기수 × 0.45초다(10대 → 4.5초). 이 값이 주기보다 짧으면
# 온라인 표시가 깜빡이므로 여유를 둔다.
ONLINE_TIMEOUT_S = 8.0

# 활성 관계 조건이 성립했을 때 대상 기기가 값을 끌어올리는 배율.
# (예: 펌프 베어링 과열 → 냉각팬 가속, 보일러 과열 → 펌프 가압)
RELATION_BOOST = 1.35

# 태그 값 이력 보관기간 정리 주기 (초). 1시간마다.
TAG_RETENTION_INTERVAL_S = 3600.0

def _empty_index() -> dict:
    return {
        "dev_by_slave": {},     # slave_address -> device
        "dev_by_id": {},        # device_id -> device
        "pt_by_id": {},         # point_id -> point
        "pts_by_dev": {},       # device_id -> [point, ...] (byte_index 순)
        "rel_by_id": {},        # relation_id -> relation
    }


STATE: dict = {
    "db": None,
    "cache": {"devices": [], "points": [], "relations": []},
    # 캐시 조회용 O(1) 인덱스 — refresh_cache() 가 cache 와 함께 재구성한다.
    # 프레임마다 기기·포인트를 찾으므로 선형 탐색이면 기기/포인트 수에 비례해 느려진다.
    "index": _empty_index(),
    "latest": {},          # device_id -> {"last_seen": ts, "values": {point_id: value}}
    "packets": deque(maxlen=80),
    "total_packets": 0,
    "active_relations": set(),
    # 관계 활성 판정 히스테리시스 상태 (relation_id → 이전 판정에서 활성이었는가)
    "relation_latch": {},
    "ws_clients": set(),
    "simulator": engine.Simulator(interval_s=0.45),
    "serial_reader": SerialReader(),
    "started_at": time.time(),
    # 현재 활성 데이터셋 프로파일 id (factory/water/building/blank)
    "dataset": datasets_mod.DEFAULT_DATASET_ID,
    # SCADA 태그 런타임 캐시 (tags.py가 관리)
    "tags": [],
    "tags_by_point": {},
    "tag_state": {},
    "tag_inserts": 0,
    # 알람 액션 전이 감지용 (직전 alarm 상태, 런타임 쿨다운)
    "alarm_prev": {},
    "alarm_rule_fired": {},
}


async def get_db() -> aiosqlite.Connection:
    return STATE["db"]


# ---------- 캐시 & 파이프라인 ----------

async def fetch_dicts(db, sql: str, params=()) -> list[dict]:
    """SELECT 결과를 dict 리스트로 돌려준다.

    컬럼 목록을 하드코딩하지 않으므로 스키마에 컬럼이 추가돼도 깨지지 않는다.
    """
    cur = await db.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in await cur.fetchall()]


def _as_float(value, field: str, point: dict, default):
    """캐시에 올릴 숫자 필드를 float 로 정규화한다. 변환 불가면 default + 경고.

    API 검증 도입 이전에 저장된 값(예: alarm_max='high')이 남아 있어도
    프레임 처리 중 TypeError 로 기기 전체가 침묵하지 않게 하는 방어선이다.
    """
    if value is None:
        return default
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = math.nan
    if math.isfinite(v):
        return v
    print(f"[cache] 포인트 #{point.get('id')} {point.get('name')!r}: {field}={value!r} 무시"
          f" (숫자가 아님 → {default!r})", flush=True)
    return default


def _sanitize_point(p: dict) -> dict:
    p["alarm_min"] = _as_float(p.get("alarm_min"), "alarm_min", p, None)
    p["alarm_max"] = _as_float(p.get("alarm_max"), "alarm_max", p, None)
    scale = _as_float(p.get("scale"), "scale", p, 1.0)
    p["scale"] = scale if scale != 0 else 1.0
    return p


def _build_index(devs: list[dict], points: list[dict], rels: list[dict]) -> dict:
    idx = _empty_index()
    idx["dev_by_slave"] = {d["slave_address"]: d for d in devs}
    idx["dev_by_id"] = {d["id"]: d for d in devs}
    idx["pt_by_id"] = {p["id"]: p for p in points}
    for p in points:  # points 는 (device_id, byte_index) 순으로 조회된다
        idx["pts_by_dev"].setdefault(p["device_id"], []).append(p)
    idx["rel_by_id"] = {r["id"]: r for r in rels}
    return idx


async def refresh_cache():
    db = STATE["db"]
    devs = await fetch_dicts(db, "SELECT id, slave_address, name, description, pos_x, pos_y, pos_z, mesh_id FROM devices ORDER BY slave_address")
    points = [_sanitize_point(p) for p in
              await fetch_dicts(db, "SELECT * FROM data_points ORDER BY device_id, byte_index")]
    rels = await fetch_dicts(db, "SELECT * FROM data_relations")
    STATE["cache"] = {"devices": devs, "points": points, "relations": rels}
    STATE["index"] = _build_index(devs, points, rels)
    # 삭제된 관계의 히스테리시스 상태가 남으면 새 관계 id가 재사용될 때 오염된다
    live_rel_ids = {r["id"] for r in rels}
    for stale_id in [k for k in STATE["relation_latch"] if k not in live_rel_ids]:
        STATE["relation_latch"].pop(stale_id, None)
    # 시뮬레이터는 실제 등록된 기기만 폴링한다 (slave 1~10 고정 아님).
    # 데이터 포인트가 아직 없는 기기는 송출할 값이 없으므로 라운드로빈에서 제외한다.
    with_points = {p["device_id"] for p in points}
    if devs:
        STATE["simulator"].slaves = [
            d["slave_address"] for d in devs if d["id"] in with_points
        ] or list(range(1, 11))
    else:
        # blank 프로파일 — 기기가 0대면 아무것도 방송하지 않는다 (조용히 대기)
        STATE["simulator"].slaves = []
    # 태그 캐시도 함께 재구성 (데이터셋 전환 시 바인딩 재해석)
    await tags_mod.refresh_tags(db, STATE)


async def apply_dataset(dataset_id: str):
    """데이터셋 프로파일을 전환한다.

    1) 텔레메트리 포함 DB 전체 초기화 후 선택한 프로파일을 심는다
    2) 메모리 상태(최신값·패킷 버퍼·히스테리시스·카운터)를 리셋한다
    3) 시뮬레이터의 파형/스파이크 정의를 새 프로파일로 교체하고 캐시를 갱신한다

    ``blank`` 프로파일은 기기·포인트·관계가 0건이라 아무것도 심지 않는다.
    """
    ds = datasets_mod.get_dataset(dataset_id)
    if ds is None:
        raise ValueError(f"알 수 없는 데이터셋: {dataset_id}")
    db = STATE["db"]
    await dbmod.reset_and_seed(db, ds)

    s = STATE
    s["latest"].clear()
    s["packets"].clear()
    s["active_relations"].clear()
    s["relation_latch"].clear()
    s["total_packets"] = 0
    s["dataset"] = ds.id
    # 전환 후 태그/규칙 id 가 1부터 재사용된다 — 이전 프로파일의 태그 상태나
    # 알람 기준점이 남으면 새 태그에 옛 값이 보이고 가짜 알람 전이가 기록된다.
    s["tag_state"] = {}
    s["alarm_prev"] = {}
    s["alarm_rule_fired"] = {}
    s.pop("derived_last_insert", None)

    # 파형/스파이크 정의 교체 — 전환된 프로파일의 값이 방송된다
    s["simulator"].use_dataset(ds)
    await refresh_cache()
    print(f"[dataset] 데이터셋 전환: {ds.id} ({ds.name}) — 기기 {ds.device_count}대", flush=True)
    return ds


def device_by_slave(slave: int):
    return STATE["index"]["dev_by_slave"].get(slave)


def device_by_id(device_id: int):
    return STATE["index"]["dev_by_id"].get(device_id)


def point_by_id(pid: int):
    return STATE["index"]["pt_by_id"].get(pid)


def points_of_device(device_id: int) -> list[dict]:
    return STATE["index"]["pts_by_dev"].get(device_id, [])


def relation_by_id(rid: int):
    return STATE["index"]["rel_by_id"].get(rid)


def device_name(did: int) -> str:
    d = device_by_id(did)
    return d["name"] if d else f"dev#{did}"


def evaluate_relations(now: float | None = None) -> set[int]:
    """최신값과 신선도로부터 활성 관계 id 집합을 계산한다.

    시뮬레이터가 멈추면 소스 기기의 값이 오래되어 관계도 자동으로 비활성화된다
    (멈춘 뒤에도 링크가 계속 켜져 있으면 화면을 속인다).

    히스테리시스: 값이 임계값 근처를 오갈 때 관계가 매 스냅샷마다 켜졌다 꺼지는
    깜빡임을 막기 위해, 한 번 켜진 관계는 "해제 임계값"까지 값이 물러나야 꺼진다.
    이전 판정 결과는 STATE["relation_latch"] 에 기억한다.
    """
    now = time.time() if now is None else now
    active: set[int] = set()
    latch: dict[int, bool] = STATE["relation_latch"]
    for rel in STATE["cache"]["relations"]:
        rid = rel["id"]
        src_pt = point_by_id(rel["source_point_id"])
        if not src_pt:
            latch.pop(rid, None)
            continue
        dev = STATE["latest"].get(src_pt["device_id"])
        if not dev or (now - dev["last_seen"]) > ONLINE_TIMEOUT_S:
            # 소스 기기가 사라지면 즉시 해제한다 (오래된 값으로 링크를 붙들지 않는다)
            latch.pop(rid, None)
            continue
        src = dev["values"].get(rel["source_point_id"])
        if not src:
            continue
        was_active = latch.get(rid, False)
        if engine.compare_hysteresis(
            rel["condition_op"], src["value"], rel["threshold"], was_active
        ):
            active.add(rid)
            latch[rid] = True
        else:
            latch.pop(rid, None)
    return active


def peek_slave(frame: bytes):
    """프레임에서 slave 주소를 best-effort 로 추정한다 (파싱 실패 로그용)."""
    if len(frame) >= 2 and frame[0] == engine.FRAME_STX:
        return frame[1]
    return None


async def process_frame(frame: bytes, trust_raw: bool = True):
    """프레임 1개를 처리한다. (성공 여부, 사유) 를 돌려준다."""
    parsed = engine.parse_frame(frame)
    if not parsed:
        metrics.record_error("parse_error")
        metrics.log_frame_error(
            raw_hex=frame.hex(" ").upper(),
            reason="형식 오류 또는 CRC 불일치",
            slave=peek_slave(frame),
            crc_ok=False,
        )
        return False, "형식 오류 또는 CRC 불일치"
    addr, payload = parsed
    dev = device_by_slave(addr)
    if not dev:
        metrics.record_error("unknown_slave")
        metrics.log_frame_error(
            raw_hex=frame.hex(" ").upper(),
            reason=f"등록되지 않은 slave 주소 {addr}",
            slave=addr,
            crc_ok=True,
        )
        return False, f"등록되지 않은 slave 주소 {addr}"
    points = points_of_device(dev["id"])

    now = time.time()
    values = []
    values_by_id = {}
    for p in points:
        start = p["byte_index"]
        end = start + p["byte_length"]
        if end > len(payload):
            continue
        raw = payload[start:end]
        try:
            v = engine.decode_value(raw, p["data_type"]) * p["scale"]
        except Exception:
            continue
        if not math.isfinite(v):
            # NaN/Inf는 JSON "NaN"으로 직렬화돼 프런트 JSON.parse 를 깨뜨린다 → 제외
            continue
        alarm = None
        if p["alarm_max"] is not None and v > p["alarm_max"]:
            alarm = "high"
        elif p["alarm_min"] is not None and v < p["alarm_min"]:
            alarm = "low"
        item = {
            "point_id": p["id"],
            "name": p["name"],
            "value": round(v, 3),
            "unit": p["unit"] or "",
            "alarm": alarm,
            "min": p["alarm_min"],
            "max": p["alarm_max"],
        }
        values.append(item)
        values_by_id[p["id"]] = item

    STATE["latest"][dev["id"]] = {
        "last_seen": now,
        "slave": addr,
        "values": values_by_id,
        "items": values,
    }
    STATE["total_packets"] += 1
    raw_hex = frame.hex(" ").upper()
    summary = ", ".join(f"{v['name']}={v['value']}{v['unit']}" for v in values[:3])
    alarm_count = sum(1 for v in values if v["alarm"])

    # 관측성 — Prometheus 지표 갱신 + 구조화 프레임 로그(JSON 1줄)
    metrics.record_packet(dev["name"], addr)
    metrics.set_alarms(dev["name"], alarm_count)
    metrics.log_frame(
        slave=addr,
        device=dev["name"],
        hex_str=raw_hex,
        summary=summary,
        alarm=alarm_count > 0,
        crc_ok=True,
    )

    # 관계 평가 — 최신값 기준으로 다시 계산 (프레임마다 교체되므로 오래된 상태가 남지 않는다)
    STATE["active_relations"] = evaluate_relations(now)

    # Raw Hex 콘솔 '해석' 열용 — 이름/값/단위/알람만 담은 경량 복사본.
    # (point_id·경계값은 콘솔에서 쓰이지 않으므로 WS 페이로드에서 제외한다.
    #  summary 는 기존대로 앞 3개 값만 담는다.)
    packet_values = [
        {
            "name": v["name"],
            "value": v["value"],
            "unit": v["unit"],
            "alarm": v["alarm"],
        }
        for v in values
    ]
    STATE["packets"].appendleft({
        "ts": now,
        "device": dev["name"],
        "slave": addr,
        "hex": raw_hex,
        "summary": summary,
        "values": packet_values,
    })

    db = STATE["db"]
    # 태그 값 기록 (바인딩된 태그가 없으면 즉시 반환)
    await tags_mod.record_frame_values(db, STATE, values)

    # 로깅 (비동기, 200행마다 정리)
    await db.execute(
        "INSERT INTO telemetry_logs (device_id, raw_hex, parsed) VALUES (?,?,?)",
        (dev["id"], raw_hex, json.dumps([{**v, "device": dev["name"]} for v in values], ensure_ascii=False)),
    )
    if STATE["total_packets"] % 50 == 0:
        await db.execute("DELETE FROM telemetry_logs WHERE id < (SELECT MAX(id) FROM telemetry_logs) - 1000")
    await db.commit()
    return True, "ok"


def fallback_value(point: dict, t: float) -> float:
    """웨이브 정의가 없는 포인트용 기본 파형 (알람 범위 중간값 기준).

    사용자가 Tab2에서 새로 만든 포인트도 0이 아니라 그럴듯한 값으로 흐른다.
    """
    lo = point["alarm_min"] if point["alarm_min"] is not None else 0.0
    hi = point["alarm_max"] if point["alarm_max"] is not None else lo + 100.0
    if hi <= lo:
        hi = lo + 1.0
    mid = (lo + hi) / 2.0
    span = (hi - lo) * 0.25
    phase = point.get("id") or 0
    return max(lo, min(hi, mid + span * math.sin(2 * math.pi * t / 30.0 + phase)))


def apply_relation_boost(value: float, point: dict) -> float:
    """활성 관계 조건이 성립했을 때 대상 값을 가동(상승)시킨다.

    알람 상한을 넘지 않도록 제한해 값이 무한 증폭되지 않게 한다.
    """
    v = value * RELATION_BOOST
    hi = point.get("alarm_max")
    lo = point.get("alarm_min")
    if hi is not None:
        v = min(v, hi)
    if lo is not None:
        v = max(v, lo)
    return v


def relation_boosted_point_ids(slave: int) -> set[int]:
    """활성 관계로 인해 가동해야 하는 대상 포인트 id (대상 기기 = slave)."""
    out: set[int] = set()
    for rid in evaluate_relations():
        rel = relation_by_id(rid)
        if not rel:
            continue
        tgt_pt = point_by_id(rel["target_point_id"])
        if not tgt_pt:
            continue
        tgt_dev = device_by_id(tgt_pt["device_id"])
        if tgt_dev and tgt_dev["slave_address"] == slave:
            out.add(tgt_pt["id"])
    return out


async def simulator_handler(slave: int, values: dict[str, float]):
    """시뮬레이터 값 → 실제 프레임으로 조립 → 실제 파서 경로로 처리."""
    dev = device_by_slave(slave)
    if not dev:
        return
    points = points_of_device(dev["id"])
    if not points:
        return
    boosted = relation_boosted_point_ids(slave)
    now = time.time()
    payload = bytearray(max((p["byte_index"] + p["byte_length"] for p in points), default=0))
    for p in points:
        v = values.get(p["name"])
        if v is None:
            v = fallback_value(p, now)
        if p["id"] in boosted:
            v = apply_relation_boost(v, p)
        try:
            raw = engine.encode_value(v, p["data_type"], p["scale"])
        except Exception as exc:
            # 포인트 하나의 정의 오류로 기기 전체가 침묵하지 않도록 해당 포인트만 건너뛴다
            print(f"[simulator] {dev['name']}/{p['name']} 인코딩 실패(스킵): {exc}", flush=True)
            continue
        if len(raw) != p["byte_length"]:
            print(f"[simulator] {dev['name']}/{p['name']} 바이트 길이 불일치(스킵): {len(raw)} != {p['byte_length']}", flush=True)
            continue
        payload[p["byte_index"]:p["byte_index"] + p["byte_length"]] = raw
    frame = engine.build_frame(slave, bytes(payload))
    await process_frame(frame)


# ---------- 스냅샷 & 브로드캐스트 ----------

def refresh_metrics():
    """Prometheus 게이지를 앱 상태로부터 다시 계산한다.

    WS 클라이언트가 없으면 build_snapshot() 이 호출되지 않아 게이지가
    굳어버릴 수 있다. /metrics 핸들러가 이 함수를 호출해 항상 최신 값을
    노출하도록 한다.
    """
    metrics.refresh_gauges(STATE, ONLINE_TIMEOUT_S)


def build_snapshot():
    now = time.time()
    active_ids = evaluate_relations(now)
    STATE["active_relations"] = active_ids
    refresh_metrics()
    devices_out = []
    for d in STATE["cache"]["devices"]:
        live = STATE["latest"].get(d["id"])
        items = live["items"] if live else []
        online = bool(live) and (now - live["last_seen"]) < ONLINE_TIMEOUT_S
        alarms = sum(1 for v in items if v["alarm"])
        devices_out.append({
            "id": d["id"],
            "slave_address": d["slave_address"],
            "name": d["name"],
            "description": d["description"],
            "pos_x": d["pos_x"], "pos_y": d["pos_y"], "pos_z": d["pos_z"],
            "mesh_id": d["mesh_id"],
            "online": online,
            "last_seen": live["last_seen"] if live else None,
            "values": items,
            "alarms": alarms,
        })
    active = []
    for rel in STATE["cache"]["relations"]:
        if rel["id"] in active_ids:
            src_pt = point_by_id(rel["source_point_id"])
            tgt_pt = point_by_id(rel["target_point_id"])
            active.append({
                "id": rel["id"],
                "source_point_id": rel["source_point_id"],
                "target_point_id": rel["target_point_id"],
                "description": rel["description"],
                "color": rel["color"],
                "source_device_id": src_pt["device_id"] if src_pt else None,
                "target_device_id": tgt_pt["device_id"] if tgt_pt else None,
            })
    return {
        "type": "snapshot",
        "ts": now,
        "devices": devices_out,
        "active_relations": active,
        "packets": list(STATE["packets"])[:30],
        "total_packets": STATE["total_packets"],
        "simulator": STATE["simulator"].running,
        "serial": STATE["serial_reader"].as_dict(),
        "uptime_s": round(now - STATE["started_at"], 1),
        "tags": tags_mod.tag_snapshot(STATE),
    }


async def broadcast_loop():
    while True:
        await asyncio.sleep(0.3)
        # 기기가 침묵하면 그 포인트 태그는 마지막 값을 'stale' 품질로 표시한다
        # (SCADA 에서 오래된 값을 'good' 으로 보여주면 운전원을 속인다).
        if tags_mod.mark_stale_tags(STATE, time.time(), ONLINE_TIMEOUT_S):
            STATE["derived_pending"] = True   # 파생 태그에도 품질을 전파
        # 파생 태그는 프레임 배치가 끝난 뒤(= 브로드캐스트 직전) 1회만 평가한다.
        if STATE.pop("derived_pending", False):
            try:
                await tags_mod.evaluate_expression_tags(STATE["db"], STATE)
            except Exception as exc:  # noqa: BLE001 — 평가 실패가 브로드캐스트를 막아선 안 됨
                print(f"[tags] 파생 태그 평가 실패: {exc}", flush=True)
        try:
            await alarms_mod.check_alarm_transitions(STATE["db"], STATE)
        except Exception as exc:  # noqa: BLE001 — 알람 엔진 실패가 브로드캐스트를 막아선 안 됨
            print(f"[alarms] 전이 감지 실패: {exc}", flush=True)
        clients = list(STATE["ws_clients"])
        if not clients:
            continue
        msg = json.dumps(build_snapshot(), ensure_ascii=False)
        stale = []
        for ws in clients:
            try:
                await ws.send_text(msg)
            except Exception:
                stale.append(ws)
        for ws in stale:
            STATE["ws_clients"].discard(ws)


async def tag_retention_loop():
    """태그 값 이력 보관기간 정리 (주기적 트림).

    보관기간은 ``FIELDMON_TAG_HISTORY_DAYS`` (기본 7일).
    시작 직후 1회 정리하고, 이후 ``TAG_RETENTION_INTERVAL_S`` 마다 반복한다.
    """
    days = tags_mod.tag_history_days()
    while True:
        try:
            await tags_mod.prune_tag_values(STATE["db"], days)
            await alarms_mod.prune_alarm_history(STATE["db"], days)
        except Exception as exc:
            print(f"[tags] 이력 정리 실패: {exc}", flush=True)
        await asyncio.sleep(TAG_RETENTION_INTERVAL_S)


# ---------- 입출력 모드 (시뮬레이터 ↔ 실 시리얼) ----------

async def apply_io_mode():
    """serial_configs 를 읽어 시뮬레이터 또는 실제 시리얼 리더를 켠다.

    simulator=1 → 시뮬레이터만 구동, 실제 포트는 열지 않는다.
    simulator=0 → 시뮬레이터 정지, 설정된 포트에서 실데이터를 읽는다.
    FIELDMON_SERIAL_PORT 환경변수가 있으면 DB의 port를 덮어쓴다 (Docker 패스스루용).
    """
    db = STATE["db"]
    row = await (await db.execute(
        "SELECT simulator, port, baudrate, data_bits, parity, stop_bits, frame_timeout_ms FROM serial_configs WHERE id=1"
    )).fetchone()
    reader = STATE["serial_reader"]
    if not row:
        return
    simulator_on = bool(row[0])
    if simulator_on:
        await reader.stop()
        STATE["simulator"].start(simulator_handler)
        print("[io] 시뮬레이터 모드", flush=True)
        return
    STATE["simulator"].stop()
    cfg = {"port": row[1], "baudrate": row[2], "data_bits": row[3], "parity": row[4],
           "stop_bits": row[5], "frame_timeout_ms": row[6]}
    env_port = os.environ.get("FIELDMON_SERIAL_PORT")
    if env_port:
        cfg["port"] = env_port
    await reader.start(cfg, process_frame)
    print(f"[io] 실 시리얼 모드: {cfg['port']} @ {cfg['baudrate']}", flush=True)


# ---------- 앱 초기화 ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(DB_PATH)
    await db.execute("PRAGMA foreign_keys=ON")
    # WAL: 프레임마다 커밋하는 쓰기 부하에서 fsync 를 크게 줄이고, 백업 같은
    # 읽기가 쓰기를 막지 않게 한다. synchronous=NORMAL 은 WAL 에서 권장되는
    # 설정으로, 정전 시 마지막 커밋 몇 건만 잃을 수 있고 DB 가 깨지지는 않는다.
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA synchronous=NORMAL")
    await db.execute("PRAGMA busy_timeout=5000")
    STATE["db"] = db
    await dbmod.create_schema(db)
    # 최초 부팅이면 FIELDMON_SEED_DATASET 프로파일을 심고,
    # 이미 데이터가 있으면 활성 프로파일을 DB 설정에서 복원한다.
    await dbmod.seed_if_empty(db, dataset=SEED_DATASET)
    await dbmod.ensure_sample_tags(db)
    current = await dbmod.resolve_current_dataset(db)
    ds = datasets_mod.get_dataset(current) or datasets_mod.get_dataset(datasets_mod.DEFAULT_DATASET_ID)
    if ds is not None:
        STATE["dataset"] = ds.id
        # 시뮬레이터가 현재 프로파일의 파형/스파이크로 방송하도록 교체
        STATE["simulator"].use_dataset(ds)
    await refresh_cache()
    await apply_io_mode()
    btask = asyncio.create_task(broadcast_loop())
    ttask = asyncio.create_task(tag_retention_loop())
    try:
        yield
    finally:
        btask.cancel()
        with suppress(asyncio.CancelledError):
            await btask
        ttask.cancel()
        with suppress(asyncio.CancelledError):
            await ttask
        STATE["simulator"].stop()
        await STATE["serial_reader"].stop()
        await db.close()


app = FastAPI(title="FieldMon API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

from . import routes
routes.register(app)
