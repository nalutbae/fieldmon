"""REST + WebSocket 라우트."""

import json
import shutil
import time

import aiosqlite
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from . import db as dbmod
from . import main as state
from .engine import Simulator

router = APIRouter()


# ---------- 헬퍼 ----------

async def row_to_dict(cursor, row):
    return {d[0]: v for d, v in zip(cursor.description, row)}


def now_iso():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------- 상태 ----------

@router.get("/api/health")
async def health():
    return {"ok": True, "service": "fieldmon", "uptime_s": round(time.time() - state.STATE["started_at"], 1)}


@router.get("/api/stats")
async def stats():
    s = state.STATE
    return {
        "total_packets": s["total_packets"],
        "devices_online": sum(1 for d in s["cache"]["devices"] if d["id"] in s["latest"]
                              and time.time() - s["latest"][d["id"]]["last_seen"] < 5),
        "relations_active": len(s["active_relations"]),
        "simulator": s["simulator"].running,
    }


# ---------- 시리얼 설정 ----------

@router.get("/api/serial/config")
async def get_serial_config():
    db = state.STATE["db"]
    row = await (await db.execute("SELECT * FROM serial_configs WHERE id=1")).fetchone()
    if not row:
        raise HTTPException(404, "serial config missing")
    keys = ["id", "port", "baudrate", "data_bits", "parity", "stop_bits", "frame_timeout_ms", "simulator", "updated_at"]
    return dict(zip(keys, row))


@router.put("/api/serial/config")
async def update_serial_config(payload: dict):
    db = state.STATE["db"]
    allowed = {"port": str, "baudrate": int, "data_bits": int, "parity": str, "stop_bits": int, "frame_timeout_ms": int, "simulator": int}
    sets, args = [], []
    for k, v in payload.items():
        if k in allowed:
            sets.append(f"{k}=?")
            args.append(int(v) if k in ("baudrate", "data_bits", "stop_bits", "frame_timeout_ms", "simulator") else v)
    if sets:
        sets.append("updated_at=datetime('now')")
        await db.execute(f"UPDATE serial_configs SET {', '.join(sets)} WHERE id=1", args)
        await db.commit()
    # 시뮬레이터 반영
    if "simulator" in payload:
        if int(payload["simulator"]):
            state.STATE["simulator"].start(state.simulator_handler)
        else:
            state.STATE["simulator"].stop()
    return await get_serial_config()


@router.get("/api/serial/ports")
async def list_ports():
    try:
        from serial.tools import list_ports as lp
        ports = [{"device": p.device, "description": p.description, "hwid": p.hwid} for p in lp.comports()]
    except Exception:
        ports = []
    return {"ports": ports}


@router.post("/api/serial/simulator")
async def set_simulator(payload: dict):
    enabled = bool(payload.get("enabled", True))
    db = state.STATE["db"]
    await db.execute("UPDATE serial_configs SET simulator=? WHERE id=1", (1 if enabled else 0,))
    await db.commit()
    if enabled:
        state.STATE["simulator"].start(state.simulator_handler)
    else:
        state.STATE["simulator"].stop()
    return {"simulator": enabled}


# ---------- 기기 CRUD ----------

DEVICE_COLS = ["slave_address", "name", "description", "pos_x", "pos_y", "pos_z", "mesh_id"]


@router.get("/api/devices")
async def list_devices():
    return {"devices": state.STATE["cache"]["devices"]}


@router.post("/api/devices")
async def create_device(payload: dict):
    db = state.STATE["db"]
    slave = int(payload["slave_address"])
    if not (1 <= slave <= 247):
        raise HTTPException(400, "slave_address는 1~247")
    try:
        cur = await db.execute(
            "INSERT INTO devices (slave_address, name, description, pos_x, pos_y, pos_z, mesh_id) VALUES (?,?,?,?,?,?,?)",
            (slave, payload.get("name", f"Device {slave}"), payload.get("description", ""),
             float(payload.get("pos_x", 0)), float(payload.get("pos_y", 0)), float(payload.get("pos_z", 0)),
             payload.get("mesh_id", "box")),
        )
        await db.commit()
    except aiosqlite.IntegrityError:
        raise HTTPException(409, f"slave_address {slave} 이미 존재")
    await state.refresh_cache()
    return {"id": cur.lastrowid}


@router.put("/api/devices/{device_id}")
async def update_device(device_id: int, payload: dict):
    db = state.STATE["db"]
    allowed = {"slave_address": int, "name": str, "description": str, "pos_x": float, "pos_y": float, "pos_z": float, "mesh_id": str}
    sets, args = [], []
    for k, v in payload.items():
        if k in allowed:
            sets.append(f"{k}=?")
            args.append(allowed[k](v) if k != "slave_address" else int(v))
    if not sets:
        raise HTTPException(400, "수정할 필드가 없습니다")
    args.append(device_id)
    await db.execute(f"UPDATE devices SET {', '.join(sets)} WHERE id=?", args)
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


@router.delete("/api/devices/{device_id}")
async def delete_device(device_id: int):
    db = state.STATE["db"]
    await db.execute("DELETE FROM devices WHERE id=?", (device_id,))
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


# ---------- 데이터 포인트 ----------

@router.get("/api/datapoints")
async def list_datapoints(device_id: int | None = None):
    pts = state.STATE["cache"]["points"]
    if device_id is not None:
        pts = [p for p in pts if p["device_id"] == device_id]
    return {"data_points": pts}


@router.post("/api/datapoints")
async def create_datapoint(payload: dict):
    db = state.STATE["db"]
    cur = await db.execute(
        "INSERT INTO data_points (device_id, name, byte_index, byte_length, data_type, scale, unit, alarm_min, alarm_max)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (int(payload["device_id"]), payload["name"], int(payload["byte_index"]), int(payload["byte_length"]),
         payload.get("data_type", "UINT16").upper(), float(payload.get("scale", 1.0)),
         payload.get("unit", ""), payload.get("alarm_min"), payload.get("alarm_max")),
    )
    await db.commit()
    await state.refresh_cache()
    return {"id": cur.lastrowid}


@router.put("/api/datapoints/{point_id}")
async def update_datapoint(point_id: int, payload: dict):
    db = state.STATE["db"]
    allowed = {"device_id": int, "name": str, "byte_index": int, "byte_length": int,
               "data_type": str, "scale": float, "unit": str, "alarm_min": float, "alarm_max": float}
    sets, args = [], []
    for k, v in payload.items():
        if k in allowed and v is not None:
            sets.append(f"{k}=?")
            args.append(allowed[k](v) if k != "data_type" else str(v).upper())
    if sets:
        args.append(point_id)
        await db.execute(f"UPDATE data_points SET {', '.join(sets)} WHERE id=?", args)
        await db.commit()
        await state.refresh_cache()
    return {"ok": True}


@router.delete("/api/datapoints/{point_id}")
async def delete_datapoint(point_id: int):
    db = state.STATE["db"]
    await db.execute("DELETE FROM data_points WHERE id=?", (point_id,))
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


# ---------- 데이터 관계 ----------

@router.get("/api/relations")
async def list_relations():
    return {"relations": state.STATE["cache"]["relations"]}


@router.post("/api/relations")
async def create_relation(payload: dict):
    db = state.STATE["db"]
    cur = await db.execute(
        "INSERT INTO data_relations (source_point_id, target_point_id, condition_op, threshold, description, color)"
        " VALUES (?,?,?,?,?,?)",
        (int(payload["source_point_id"]), int(payload["target_point_id"]),
         payload.get("condition_op", ">"), float(payload["threshold"]),
         payload.get("description", ""), payload.get("color", "#22d3ee")),
    )
    await db.commit()
    await state.refresh_cache()
    return {"id": cur.lastrowid}


@router.put("/api/relations/{relation_id}")
async def update_relation(relation_id: int, payload: dict):
    db = state.STATE["db"]
    allowed = {"source_point_id": int, "target_point_id": int, "condition_op": str,
               "threshold": float, "description": str, "color": str}
    sets, args = [], []
    for k, v in payload.items():
        if k in allowed:
            sets.append(f"{k}=?")
            args.append(allowed[k](v) if k != "condition_op" else str(v))
    if sets:
        args.append(relation_id)
        await db.execute(f"UPDATE data_relations SET {', '.join(sets)} WHERE id=?", args)
        await db.commit()
        await state.refresh_cache()
    return {"ok": True}


@router.delete("/api/relations/{relation_id}")
async def delete_relation(relation_id: int):
    db = state.STATE["db"]
    await db.execute("DELETE FROM data_relations WHERE id=?", (relation_id,))
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


# ---------- 로그 ----------

@router.get("/api/logs")
async def list_logs(limit: int = 50, device_id: int | None = None):
    db = state.STATE["db"]
    lim = max(1, min(limit, 500))
    if device_id:
        cur = await db.execute(
            "SELECT l.id, l.ts, l.device_id, d.name AS device_name, l.raw_hex, l.parsed "
            "FROM telemetry_logs l LEFT JOIN devices d ON d.id = l.device_id "
            "WHERE l.device_id=? ORDER BY l.id DESC LIMIT ?", (device_id, lim))
    else:
        cur = await db.execute(
            "SELECT l.id, l.ts, l.device_id, d.name AS device_name, l.raw_hex, l.parsed "
            "FROM telemetry_logs l LEFT JOIN devices d ON d.id = l.device_id "
            "ORDER BY l.id DESC LIMIT ?", (lim,))
    rows = await cur.fetchall()
    out = []
    for r in rows:
        parsed = json.loads(r[5]) if r[5] else []
        out.append({"id": r[0], "ts": r[1], "device_id": r[2], "device_name": r[3], "raw_hex": r[4], "parsed": parsed})
    return {"logs": out}


# ---------- DB 관리 ----------

@router.post("/api/db/backup")
async def db_backup():
    src = state.DATA_DIR / "fieldmon.db"
    dst = state.DATA_DIR / f"fieldmon-backup-{time.strftime('%Y%m%d-%H%M%S')}.db"
    shutil.copy2(src, dst)
    return FileResponse(dst, filename=dst.name, media_type="application/octet-stream")


@router.post("/api/db/reset")
async def db_reset():
    db = state.STATE["db"]
    await db.execute("DELETE FROM telemetry_logs")
    await db.execute("DELETE FROM data_relations")
    await db.execute("DELETE FROM data_points")
    await db.execute("DELETE FROM devices")
    await state.dbmod.seed_if_empty(db)
    await state.refresh_cache()
    return {"ok": True, "message": "초기 시드 데이터로 재설정되었습니다."}


# ---------- 원시 패킷 수동 주입 (디버깅용) ----------

@router.post("/api/serial/inject")
async def inject_packet(payload: dict):
    hexstr = payload.get("hex", "")
    try:
        raw = bytes.fromhex(hexstr.replace(" ", ""))
    except ValueError:
        raise HTTPException(400, "hex 형식 오류")
    await state.process_frame(raw)
    return {"ok": True, "bytes": len(raw)}


# ---------- WebSocket ----------

@router.websocket("/ws/telemetry")
async def ws_telemetry(ws: WebSocket):
    await ws.accept()
    state.STATE["ws_clients"].add(ws)
    try:
        await ws.send_text(json.dumps(state.build_snapshot(), ensure_ascii=False))
        while True:
            await ws.receive_text()  # ping/pong 유지용; 서버는 브로드캐스트만 사용
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        state.STATE["ws_clients"].discard(ws)


def register(app):
    app.include_router(router)
