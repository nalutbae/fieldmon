"""REST + WebSocket 라우트."""

import json
import sqlite3
import time

import aiosqlite
from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import engine
from . import main as state
from . import metrics as metrics_mod

router = APIRouter()


# ---------- 헬퍼 ----------

def require_fields(payload: dict, *keys: str) -> None:
    """필수 필드가 없으면 400 (KeyError → 500 으로 새는 것을 막는다)."""
    missing = [k for k in keys if payload.get(k) is None]
    if missing:
        raise HTTPException(400, f"필수 항목 누락: {', '.join(missing)}")


def as_bool(value, default: bool = True) -> bool:
    """프런트에서 bool/0-1/"true" 등 여러 형태로 올 수 있어 관대하게 해석한다."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "enable", "enabled")
    return default


def validate_point_type(data_type: str, byte_length) -> tuple[str, int]:
    """(정규화된 data_type, 확정된 byte_length) 반환. 잘못된 타입/길이는 400.

    미지원 타입을 그대로 저장하면 시뮬레이터가 그 기기의 프레임을 통째로 못 만들어
    기기 한 대가 침묵하므로, 저장 전에 반드시 막는다.
    """
    dt = (data_type or "").upper()
    try:
        natural = engine.type_byte_length(dt)
    except ValueError:
        raise HTTPException(
            400,
            f"지원하지 않는 data_type: {data_type} (사용 가능: {', '.join(sorted(engine.DATA_TYPE_BYTES))})",
        )
    if byte_length is None:
        return dt, natural
    try:
        blen = int(byte_length)
    except (TypeError, ValueError):
        raise HTTPException(400, f"byte_length는 정수여야 합니다: {byte_length!r}")
    if blen != natural:
        raise HTTPException(400, f"data_type {dt}의 바이트 길이는 {natural}이어야 합니다 (요청: {blen})")
    return dt, blen


async def fetch_one(db, sql: str, params=()):
    cur = await db.execute(sql, params)
    return await cur.fetchone()


async def row_exists(db, table: str, row_id: int) -> bool:
    """행 존재 여부. 테이블명은 코드 내부 상수만 사용하므로 인젝션 위험이 없다."""
    cur = await db.execute(f"SELECT 1 FROM {table} WHERE id=?", (row_id,))
    return await cur.fetchone() is not None


def now_iso():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------- 상태 ----------

@router.get("/api/health")
async def health():
    return {"ok": True, "service": "fieldmon", "uptime_s": round(time.time() - state.STATE["started_at"], 1)}


# ---------- 관측성 (Prometheus) ----------

@router.get("/metrics")
async def prometheus_metrics():
    """Prometheus 스크레이프 엔드포인트 (text/plain).

    Prometheus 기본 경로 규약에 맞춰 `/metrics` 로 노출한다 (docker-compose 의
    prometheus 서비스가 backend:8710/metrics 를 5초마다 긁는다).

    게이지(활성 관계·온라인·알람·시뮬레이터·시리얼)는 요청 시점에 앱 상태로
    다시 계산하므로 WS 클라이언트가 없어도 최신 값이 노출된다.
    """
    state.refresh_metrics()
    return Response(
        content=generate_latest(metrics_mod.REGISTRY),
        media_type=CONTENT_TYPE_LATEST,
    )


@router.get("/api/stats")
async def stats():
    s = state.STATE
    db = s["db"]
    now = time.time()
    log_row = await fetch_one(db, "SELECT COUNT(*) FROM telemetry_logs")
    last_row = await fetch_one(db, "SELECT MAX(ts) FROM telemetry_logs")
    online = 0
    alarms = 0
    for d in s["cache"]["devices"]:
        live = s["latest"].get(d["id"])
        if live and (now - live["last_seen"]) < state.ONLINE_TIMEOUT_S:
            online += 1
            alarms += sum(1 for v in live["items"] if v["alarm"])
    return {
        "total_packets": s["total_packets"],
        "devices_online": online,
        "devices_total": len(s["cache"]["devices"]),
        "relations_active": len(state.evaluate_relations(now)),
        "simulator": s["simulator"].running,
        "alarms": alarms,
        "telemetry_logs": log_row[0] if log_row else 0,
        "last_packet_ts": last_row[0] if last_row else None,
    }


# ---------- 시리얼 설정 ----------

@router.get("/api/serial/config")
async def get_serial_config():
    db = state.STATE["db"]
    row = await fetch_one(db, "SELECT * FROM serial_configs WHERE id=1")
    if not row:
        raise HTTPException(404, "serial config missing")
    keys = ["id", "port", "baudrate", "data_bits", "parity", "stop_bits", "frame_timeout_ms", "simulator", "updated_at"]
    return dict(zip(keys, row))


@router.put("/api/serial/config")
async def update_serial_config(payload: dict):
    db = state.STATE["db"]
    allowed = {"port": str, "baudrate": int, "data_bits": int, "parity": str,
               "stop_bits": int, "frame_timeout_ms": int, "simulator": int}
    sets, args = [], []
    for k, v in payload.items():
        if k not in allowed or v is None:
            continue
        try:
            coerced = allowed[k](v)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{k} 값이 올바르지 않습니다: {v!r}")
        if k == "parity" and coerced.upper() not in ("N", "E", "O"):
            raise HTTPException(400, "parity는 N/E/O 중 하나여야 합니다")
        if k == "baudrate" and not (1200 <= coerced <= 4000000):
            raise HTTPException(400, "baudrate는 1200~4000000 범위여야 합니다")
        if k == "data_bits" and coerced not in (7, 8):
            raise HTTPException(400, "data_bits는 7 또는 8이어야 합니다")
        if k == "stop_bits" and coerced not in (1, 2):
            raise HTTPException(400, "stop_bits는 1 또는 2이어야 합니다")
        sets.append(f"{k}=?")
        args.append(coerced)
    if not sets:
        raise HTTPException(400, "수정할 필드가 없습니다")
    sets.append("updated_at=datetime('now')")
    await db.execute(f"UPDATE serial_configs SET {', '.join(sets)} WHERE id=1", args)
    await db.commit()
    # 시리얼 관련 설정이 바뀌면 입출력 모드를 재적용
    await state.apply_io_mode()
    print(f"[serial] 설정 변경 반영: {payload}", flush=True)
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
    enabled = as_bool(payload.get("enabled", True))
    db = state.STATE["db"]
    await db.execute("UPDATE serial_configs SET simulator=? WHERE id=1", (1 if enabled else 0,))
    await db.commit()
    await state.apply_io_mode()
    print(f"[serial] 시뮬레이터 {'ON' if enabled else 'OFF'}", flush=True)
    return {"simulator": enabled}


@router.get("/api/serial/status")
async def serial_status():
    s = state.STATE["serial_reader"].as_dict()
    s["simulator"] = state.STATE["simulator"].running
    return s


# ---------- 기기 CRUD ----------

DEVICE_COLS = ["slave_address", "name", "description", "pos_x", "pos_y", "pos_z", "mesh_id"]


@router.get("/api/devices")
async def list_devices():
    return {"devices": state.STATE["cache"]["devices"]}


@router.post("/api/devices")
async def create_device(payload: dict):
    require_fields(payload, "slave_address")
    db = state.STATE["db"]
    try:
        slave = int(payload["slave_address"])
    except (TypeError, ValueError):
        raise HTTPException(400, "slave_address는 정수여야 합니다")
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
        if k in allowed and v is not None:
            sets.append(f"{k}=?")
            args.append(allowed[k](v) if k != "slave_address" else int(v))
    if not sets:
        raise HTTPException(400, "수정할 필드가 없습니다")
    if not await row_exists(db, "devices", device_id):
        raise HTTPException(404, f"기기 {device_id} 없음")
    args.append(device_id)
    cur = await db.execute(f"UPDATE devices SET {', '.join(sets)} WHERE id=?", args)
    if cur.rowcount == 0:
        await db.rollback()
        raise HTTPException(404, f"기기 {device_id} 없음")
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


@router.delete("/api/devices/{device_id}")
async def delete_device(device_id: int):
    db = state.STATE["db"]
    cur = await db.execute("DELETE FROM devices WHERE id=?", (device_id,))
    if cur.rowcount == 0:
        raise HTTPException(404, f"기기 {device_id} 없음")
    await db.commit()
    await state.refresh_cache()
    state.STATE["latest"].pop(device_id, None)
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
    require_fields(payload, "device_id", "name", "byte_index")
    db = state.STATE["db"]
    try:
        dev_id = int(payload["device_id"])
        byte_index = int(payload["byte_index"])
    except (TypeError, ValueError):
        raise HTTPException(400, "device_id와 byte_index는 정수여야 합니다")
    if byte_index < 0:
        raise HTTPException(400, "byte_index는 0 이상이어야 합니다")
    dt, blen = validate_point_type(payload.get("data_type", "UINT16"), payload.get("byte_length"))
    if not await row_exists(db, "devices", dev_id):
        raise HTTPException(404, f"기기 {dev_id} 없음")
    try:
        cur = await db.execute(
            "INSERT INTO data_points (device_id, name, byte_index, byte_length, data_type, scale, unit, alarm_min, alarm_max)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (dev_id, payload["name"], byte_index, blen, dt,
             float(payload.get("scale", 1.0)), payload.get("unit", ""),
             payload.get("alarm_min"), payload.get("alarm_max")),
        )
        await db.commit()
    except aiosqlite.IntegrityError as exc:
        raise HTTPException(400, f"저장할 수 없습니다: {exc}")
    await state.refresh_cache()
    return {"id": cur.lastrowid}


@router.put("/api/datapoints/{point_id}")
async def update_datapoint(point_id: int, payload: dict):
    db = state.STATE["db"]
    row = await fetch_one(db, "SELECT id, data_type, byte_length FROM data_points WHERE id=?", (point_id,))
    if not row:
        raise HTTPException(404, f"데이터 포인트 {point_id} 없음")
    cur_type, cur_len = row[1], row[2]

    # 타입을 바꾸면 바이트 길이를 맞춰준다 (변경하지 않으면 기존 값을 유지)
    new_type = (payload.get("data_type") or cur_type).upper()
    if new_type != cur_type:
        new_type, new_len = validate_point_type(new_type, payload.get("byte_length"))
    else:
        new_len = payload.get("byte_length", cur_len)

    allowed = {"device_id": int, "name": str, "byte_index": int, "byte_length": int,
               "data_type": str, "scale": float, "unit": str, "alarm_min": float, "alarm_max": float}
    sets, args = [], []
    for k, v in payload.items():
        if k not in allowed:
            continue
        if k in ("alarm_min", "alarm_max"):
            # 알람 경계는 명시적으로 null을 주면 해제할 수 있게 한다
            if v is None:
                sets.append(f"{k}=NULL")
            else:
                sets.append(f"{k}=?")
                args.append(float(v))
            continue
        if v is None:
            continue
        if k == "data_type":
            sets.append(f"{k}=?")
            args.append(new_type)
        elif k == "byte_length":
            sets.append(f"{k}=?")
            args.append(int(new_len))
        else:
            sets.append(f"{k}=?")
            args.append(allowed[k](v))
    if not sets:
        raise HTTPException(400, "수정할 필드가 없습니다")
    args.append(point_id)
    cur = await db.execute(f"UPDATE data_points SET {', '.join(sets)} WHERE id=?", args)
    if cur.rowcount == 0:
        await db.rollback()
        raise HTTPException(404, f"데이터 포인트 {point_id} 없음")
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


@router.delete("/api/datapoints/{point_id}")
async def delete_datapoint(point_id: int):
    db = state.STATE["db"]
    cur = await db.execute("DELETE FROM data_points WHERE id=?", (point_id,))
    if cur.rowcount == 0:
        raise HTTPException(404, f"데이터 포인트 {point_id} 없음")
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


# ---------- 데이터 관계 ----------

VALID_OPS = (">", "<", ">=", "<=", "==", "!=")


@router.get("/api/relations")
async def list_relations():
    return {"relations": state.STATE["cache"]["relations"]}


@router.post("/api/relations")
async def create_relation(payload: dict):
    require_fields(payload, "source_point_id", "target_point_id", "threshold")
    db = state.STATE["db"]
    op = payload.get("condition_op", ">")
    if op not in VALID_OPS:
        raise HTTPException(400, f"지원하지 않는 조건 연산자: {op} (사용 가능: {', '.join(VALID_OPS)})")
    try:
        src_id = int(payload["source_point_id"])
        tgt_id = int(payload["target_point_id"])
        threshold = float(payload["threshold"])
    except (TypeError, ValueError):
        raise HTTPException(400, "source/target_point_id와 threshold는 숫자여야 합니다")
    for pid in (src_id, tgt_id):
        if not await row_exists(db, "data_points", pid):
            raise HTTPException(404, f"데이터 포인트 {pid} 없음")
    try:
        cur = await db.execute(
            "INSERT INTO data_relations (source_point_id, target_point_id, condition_op, threshold, description, color)"
            " VALUES (?,?,?,?,?,?)",
            (src_id, tgt_id, op, threshold,
             payload.get("description", ""), payload.get("color", "#22d3ee")),
        )
        await db.commit()
    except aiosqlite.IntegrityError as exc:
        raise HTTPException(400, f"저장할 수 없습니다: {exc}")
    await state.refresh_cache()
    return {"id": cur.lastrowid}


@router.put("/api/relations/{relation_id}")
async def update_relation(relation_id: int, payload: dict):
    db = state.STATE["db"]
    allowed = {"source_point_id": int, "target_point_id": int, "condition_op": str,
               "threshold": float, "description": str, "color": str}
    sets, args = [], []
    for k, v in payload.items():
        if k not in allowed or v is None:
            continue
        if k == "condition_op" and v not in VALID_OPS:
            raise HTTPException(400, f"지원하지 않는 조건 연산자: {v} (사용 가능: {', '.join(VALID_OPS)})")
        sets.append(f"{k}=?")
        args.append(allowed[k](v))
    if not sets:
        raise HTTPException(400, "수정할 필드가 없습니다")
    args.append(relation_id)
    cur = await db.execute(f"UPDATE data_relations SET {', '.join(sets)} WHERE id=?", args)
    if cur.rowcount == 0:
        await db.rollback()
        raise HTTPException(404, f"관계 {relation_id} 없음")
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


@router.delete("/api/relations/{relation_id}")
async def delete_relation(relation_id: int):
    db = state.STATE["db"]
    cur = await db.execute("DELETE FROM data_relations WHERE id=?", (relation_id,))
    if cur.rowcount == 0:
        raise HTTPException(404, f"관계 {relation_id} 없음")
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

@router.get("/api/db/backup")
@router.post("/api/db/backup")
async def db_backup():
    """현재 DB의 일관된 스냅샷을 만든다.

    실행 중인 DB 파일을 그대로 복사하면 커밋 도중 torn write가 담길 수 있어
    SQLite 백업 API를 쓴다. GET/POST 둘 다 지원 (프런트는 GET으로 파일 다운로드).
    """
    db = state.STATE["db"]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = state.DATA_DIR / f"fieldmon-backup-{stamp}.db"
    n = 1
    while dst.exists():
        dst = state.DATA_DIR / f"fieldmon-backup-{stamp}-{n}.db"
        n += 1
    # sqlite3 백업 API는 경로 문자열이 아니라 대상 커넥션을 받는다
    dst_conn = sqlite3.connect(str(dst))
    try:
        await db.backup(dst_conn)
    finally:
        dst_conn.close()
    return FileResponse(dst, filename=dst.name, media_type="application/octet-stream")


@router.post("/api/db/reset")
async def db_reset():
    """시드 데이터로 되돌린다. 메모리 상태(최신값/패킷 버퍼/카운터)도 함께 비운다."""
    db = state.STATE["db"]
    for table in ("telemetry_logs", "data_relations", "data_points", "devices"):
        await db.execute(f"DELETE FROM {table}")
    # AUTOINCREMENT 카운터까지 되돌려 재현 가능한 상태로 만든다 (id가 1부터 다시 시작)
    try:
        await db.execute(
            "DELETE FROM sqlite_sequence WHERE name IN ('devices','data_points','data_relations','telemetry_logs')"
        )
    except aiosqlite.OperationalError:
        pass  # 아직 AUTOINCREMENT 카운터가 없는 빈 DB
    await state.dbmod.seed_if_empty(db)
    await state.refresh_cache()
    s = state.STATE
    s["latest"].clear()
    s["packets"].clear()
    s["active_relations"].clear()
    s["relation_latch"].clear()
    s["total_packets"] = 0
    print("[db] 시드 데이터로 초기화 완료", flush=True)
    return {"ok": True, "message": "초기 시드 데이터로 재설정되었습니다."}


# ---------- 원시 패킷 수동 주입 (디버깅용) ----------

@router.post("/api/serial/inject")
async def inject_packet(payload: dict):
    hexstr = str(payload.get("hex", "")).strip().replace(" ", "").replace("0x", "").replace("0X", "")
    if not hexstr:
        raise HTTPException(400, "hex 값이 비어 있습니다")
    try:
        raw = bytes.fromhex(hexstr)
    except ValueError:
        raise HTTPException(400, "hex 형식 오류")
    ok, reason = await state.process_frame(raw)
    if not ok:
        raise HTTPException(400, f"프레임 처리 실패: {reason}")
    return {"ok": True, "bytes": len(raw), "detail": reason}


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
