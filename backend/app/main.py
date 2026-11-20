"""FieldMon — 산업용 필드버스(RS-485/RS-232/EtherCAT) 모니터링 프레임워크."""

import asyncio
import json
import os
import shutil
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import db as dbmod
from . import engine

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("FIELDMON_DATA_DIR", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "fieldmon.db"

STATE: dict = {
    "db": None,
    "cache": {"devices": [], "points": [], "relations": []},
    "latest": {},          # device_id -> {"last_seen": ts, "values": {point_id: value}}
    "packets": deque(maxlen=80),
    "total_packets": 0,
    "active_relations": set(),
    "ws_clients": set(),
    "simulator": engine.Simulator(interval_s=0.45),
    "started_at": time.time(),
}


async def get_db() -> aiosqlite.Connection:
    return STATE["db"]


# ---------- 캐시 & 파이프라인 ----------

async def refresh_cache():
    db = STATE["db"]
    devs = await (await db.execute("SELECT id, slave_address, name, description, pos_x, pos_y, pos_z, mesh_id FROM devices ORDER BY slave_address")).fetchall()
    points = await (await db.execute("SELECT * FROM data_points ORDER BY device_id, byte_index")).fetchall()
    rels = await (await db.execute("SELECT * FROM data_relations")).fetchall()
    STATE["cache"] = {
        "devices": [dict(zip(["id", "slave_address", "name", "description", "pos_x", "pos_y", "pos_z", "mesh_id"], d)) for d in devs],
        "points": [dict(zip(["id", "device_id", "name", "byte_index", "byte_length", "data_type", "scale", "unit", "alarm_min", "alarm_max"], p)) for p in points],
        "relations": [dict(zip(["id", "source_point_id", "target_point_id", "condition_op", "threshold", "description", "color"], r)) for r in rels],
    }


def device_by_slave(slave: int):
    for d in STATE["cache"]["devices"]:
        if d["slave_address"] == slave:
            return d
    return None


def point_by_id(pid: int):
    for p in STATE["cache"]["points"]:
        if p["id"] == pid:
            return p
    return None


def device_name(did: int) -> str:
    for d in STATE["cache"]["devices"]:
        if d["id"] == did:
            return d["name"]
    return f"dev#{did}"


async def process_frame(frame: bytes, trust_raw: bool = True):
    parsed = engine.parse_frame(frame)
    if not parsed:
        return
    addr, payload = parsed
    dev = device_by_slave(addr)
    if not dev:
        return
    points = [p for p in STATE["cache"]["points"] if p["device_id"] == dev["id"]]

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

    # 관계 평가
    active = set()
    for rel in STATE["cache"]["relations"]:
        src = values_by_id.get(rel["source_point_id"])
        tgt = values_by_id.get(rel["target_point_id"])
        if src is None:
            # 소스가 다른 디바이스일 수 있음 → 전체 latest에서 조회
            src_pt = point_by_id(rel["source_point_id"])
            if src_pt:
                srcdev = STATE["latest"].get(src_pt["device_id"])
                src = srcdev["values"].get(rel["source_point_id"]) if srcdev else None
        if src and engine.compare(rel["condition_op"], src["value"], rel["threshold"]):
            active.add(rel["id"])
    STATE["active_relations"] = active

    STATE["packets"].appendleft({
        "ts": now,
        "device": dev["name"],
        "slave": addr,
        "hex": raw_hex,
        "summary": ", ".join(f"{v['name']}={v['value']}{v['unit']}" for v in values[:3]),
    })

    # 로깅 (비동기, 200행마다 정리)
    db = STATE["db"]
    await db.execute(
        "INSERT INTO telemetry_logs (device_id, raw_hex, parsed) VALUES (?,?,?)",
        (dev["id"], raw_hex, json.dumps([{**v, "device": dev["name"]} for v in values], ensure_ascii=False)),
    )
    if STATE["total_packets"] % 50 == 0:
        await db.execute("DELETE FROM telemetry_logs WHERE id < (SELECT MAX(id) FROM telemetry_logs) - 1000")
    await db.commit()


async def simulator_handler(slave: int, values: dict[str, float]):
    """시뮬레이터 값 → 실제 프레임으로 조립 → 실제 파서 경로로 처리."""
    dev = device_by_slave(slave)
    if not dev:
        return
    points = [p for p in STATE["cache"]["points"] if p["device_id"] == dev["id"]]
    payload = bytearray(max((p["byte_index"] + p["byte_length"] for p in points), default=0))
    for p in points:
        v = values.get(p["name"], 0.0)
        raw = engine.encode_value(v, p["data_type"], p["scale"])
        payload[p["byte_index"]:p["byte_index"] + p["byte_length"]] = raw
    frame = engine.build_frame(slave, bytes(payload))
    await process_frame(frame)


# ---------- 스냅샷 & 브로드캐스트 ----------

def build_snapshot():
    now = time.time()
    devices_out = []
    for d in STATE["cache"]["devices"]:
        live = STATE["latest"].get(d["id"])
        items = live["items"] if live else []
        online = bool(live) and (now - live["last_seen"]) < 5.0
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
        if rel["id"] in STATE["active_relations"]:
            active.append({
                "id": rel["id"],
                "source_point_id": rel["source_point_id"],
                "target_point_id": rel["target_point_id"],
                "description": rel["description"],
                "color": rel["color"],
                "source_device_id": point_by_id(rel["source_point_id"])["device_id"] if point_by_id(rel["source_point_id"]) else None,
                "target_device_id": point_by_id(rel["target_point_id"])["device_id"] if point_by_id(rel["target_point_id"]) else None,
            })
    return {
        "type": "snapshot",
        "ts": now,
        "devices": devices_out,
        "active_relations": active,
        "packets": list(STATE["packets"])[:30],
        "total_packets": STATE["total_packets"],
        "simulator": STATE["simulator"].running,
        "uptime_s": round(now - STATE["started_at"], 1),
    }


async def broadcast_loop():
    while True:
        await asyncio.sleep(0.3)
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


# ---------- 앱 초기화 ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(DB_PATH)
    await db.execute("PRAGMA foreign_keys=ON")
    STATE["db"] = db
    await dbmod.create_schema(db)
    await dbmod.seed_if_empty(db)
    await refresh_cache()
    # 시뮬레이터 모드면 시작
    row = await (await db.execute("SELECT simulator FROM serial_configs WHERE id=1")).fetchone()
    if row and row[0] == 1:
        STATE["simulator"].start(simulator_handler)
    asyncio.create_task(broadcast_loop())
    yield
    STATE["simulator"].stop()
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
