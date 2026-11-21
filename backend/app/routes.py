"""REST + WebSocket 라우트."""

import json
import sqlite3
import time

import aiosqlite
from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from urllib.parse import urlparse

from . import alarms as alarms_mod
from . import datasets as datasets_mod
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


@router.get("/api/db/reset")
@router.post("/api/db/reset")
async def db_reset():
    """시드 데이터로 되돌린다. 메모리 상태(최신값/패킷 버퍼/카운터)도 함께 비운다.

    되돌릴 프로파일은 현재 활성 데이터셋을 그대로 따른다
    (water 로 전환한 뒤 초기화하면 water 로 복원된다).
    """
    current = state.STATE.get("dataset") or datasets_mod.DEFAULT_DATASET_ID
    ds = await state.apply_dataset(current)
    print(f"[db] 시드 데이터로 초기화 완료 (데이터셋: {ds.id})", flush=True)
    return {
        "ok": True,
        "message": f"초기 데이터로 재설정되었습니다. (데이터셋: {ds.name})",
        "dataset": ds.id,
    }


# ---------- 데이터셋 프로파일 ----------

@router.get("/api/datasets")
async def list_datasets():
    """사용 가능한 데이터셋 프로파일 목록.

    각 항목: ``id`` · ``name`` · ``description`` · ``devices`` · ``points`` ·
    ``relations`` (건수) · ``current`` (활성 프로파일 여부).
    """
    current = state.STATE.get("dataset")
    return [
        ds.summary(current=ds.id == current)
        for ds in datasets_mod.list_datasets()
    ]


@router.post("/api/db/load-dataset")
async def load_dataset(payload: dict):
    """데이터셋 프로파일을 전환한다 (전체 초기화 후 시드).

    파라미터
    --------
    name : str      전환할 프로파일 id (``factory`` / ``water`` / ``building`` / ``blank``)
    confirm : bool  파괴적 작업 확인 — true 가 아니면 400 으로 거절한다

    처리 순서: 텔레메트리 포함 전체 초기화 → 선택 프로파일 시드 →
    메모리 상태(최신값/패킷/히스테리시스/카운터) 리셋 → 캐시 갱신.
    ``blank`` 는 기기·포인트·관계 0건이라 아무것도 심지 않는다.
    """
    if not as_bool(payload.get("confirm"), default=False):
        raise HTTPException(400, "confirm=true 가 필요합니다 (전체 초기화 · 파괴적 작업)")

    name = str(payload.get("name") or "").strip().lower()
    if not name:
        raise HTTPException(400, "데이터셋 이름이 필요합니다")
    ds = datasets_mod.get_dataset(name)
    if ds is None:
        available = ", ".join(d.id for d in datasets_mod.list_datasets())
        raise HTTPException(404, f"알 수 없는 데이터셋: {name} (사용 가능: {available})")

    try:
        applied = await state.apply_dataset(ds.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {
        "ok": True,
        "dataset": applied.id,
        "message": f"'{applied.name}' 데이터셋으로 전환되었습니다.",
        "devices": applied.device_count,
        "points": applied.point_count,
        "relations": applied.relation_count,
    }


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


# ---------- 태그 (SCADA 스타일) ----------

from . import tags as tags_mod

_TAG_KINDS = ("analog", "digital", "string")


async def _resolve_point_binding(db, payload: dict) -> dict:
    pid = payload.get("point_id")
    if pid is None:
        raise HTTPException(400, "source='point' 인 태그는 point_id 가 필요합니다")
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        raise HTTPException(400, "point_id는 정수여야 합니다")
    row = await (await db.execute(
        "SELECT dp.id, dp.name, d.id AS device_id, d.slave_address, d.name AS device_name"
        " FROM data_points dp JOIN devices d ON d.id = dp.device_id WHERE dp.id = ?",
        (pid,),
    )).fetchone()
    if not row:
        raise HTTPException(404, f"point_id {pid} 없음")
    return {"point_id": row[0], "point_name": row[1], "device_id": row[2],
            "device_slave": row[3], "device_name": row[4]}


def _num_or_none(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        raise HTTPException(400, f"숫자여야 합니다: {v!r}")


#: 통계 창 지원 목록 — "?window=300s|3600s|86400s"
TAG_WINDOWS = {"300s": 300, "3600s": 3600, "86400s": 86400}


def _parse_window_seconds(window: str | None) -> int:
    """'?window=300s|3600s|86400s' → 초. 순수 숫자(초)도 허용한다.

    지원하지 않는 값은 400 — 조용히 기본값으로 떨어지면 화면이 잘못된
    구간(예: 1시간)을 "조회 성공"으로 보여준다.
    """
    text = str(window or "").strip().lower()
    if not text:
        return TAG_WINDOWS["3600s"]
    if text in TAG_WINDOWS:
        return TAG_WINDOWS[text]
    # "300" → 300초, "300s" → 300초
    digits = text[:-1] if text.endswith("s") else text
    if digits.isdigit():
        seconds = int(digits)
        if seconds > 0:
            return seconds
    raise HTTPException(
        400,
        f"지원하지 않는 window: {window} (사용 가능: {', '.join(TAG_WINDOWS)} 또는 초 단위 숫자)",
    )


@router.get("/api/tag-groups")
async def list_tag_groups():
    db = state.STATE["db"]
    rows = await (await db.execute(
        "SELECT g.id, g.name, g.description, g.color, g.sort_order,"
        " (SELECT COUNT(*) FROM tags t WHERE t.group_id = g.id) AS tag_count"
        " FROM tag_groups g ORDER BY g.sort_order, g.name"
    )).fetchall()
    return {"groups": [
        {"id": r[0], "name": r[1], "description": r[2], "color": r[3],
         "sort_order": r[4], "tag_count": r[5]}
        for r in rows
    ]}


@router.post("/api/tag-groups")
async def create_tag_group(payload: dict):
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "그룹 이름이 필요합니다")
    db = state.STATE["db"]
    try:
        cur = await db.execute(
            "INSERT INTO tag_groups (name, description, color, sort_order) VALUES (?,?,?,?)",
            (name, str(payload.get("description") or ""),
             str(payload.get("color") or "#22d3ee"), int(payload.get("sort_order") or 0)),
        )
        await db.commit()
    except aiosqlite.IntegrityError:
        raise HTTPException(409, f"그룹 '{name}' 이미 존재")
    return {"id": cur.lastrowid, "name": name}


@router.delete("/api/tag-groups/{group_id}")
async def delete_tag_group(group_id: int):
    db = state.STATE["db"]
    cur = await db.execute("DELETE FROM tag_groups WHERE id=?", (group_id,))
    if cur.rowcount == 0:
        await db.rollback()
        raise HTTPException(404, f"그룹 {group_id} 없음")
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


@router.get("/api/tags")
async def list_tags():
    return {"tags": [tags_mod.tag_public(t, state.STATE) for t in state.STATE.get("tags", [])]}


@router.post("/api/tags")
async def create_tag(payload: dict):
    require_fields(payload, "name")
    name = str(payload["name"]).strip()
    if not name:
        raise HTTPException(400, "태그 이름이 필요합니다")
    kind = str(payload.get("kind") or "analog")
    if kind not in _TAG_KINDS:
        raise HTTPException(400, f"kind 는 {', '.join(_TAG_KINDS)} 중 하나여야 합니다")
    source = str(payload.get("source") or "point")
    if source not in ("point", "manual", "expression"):
        raise HTTPException(400, "source 는 point | manual | expression 중 하나여야 합니다")

    expression = payload.get("expression")
    if source == "expression":
        expression = str(expression or "").strip()
        if not expression:
            raise HTTPException(400, "수식(expression)이 비어 있습니다")
        err = tags_mod.validate_expression(state.STATE.get("tags", []), name, expression)
        if err:
            raise HTTPException(400, f"수식 오류: {err}")
    else:
        expression = None

    db = state.STATE["db"]
    binding = {"point_id": None, "device_id": None, "device_slave": None,
               "device_name": None, "point_name": None}
    if source == "point":
        binding = await _resolve_point_binding(db, payload)

    group_id = payload.get("group_id")
    if group_id is not None:
        if not await row_exists(db, "tag_groups", int(group_id)):
            raise HTTPException(404, f"그룹 {group_id} 없음")
        group_id = int(group_id)

    try:
        cur = await db.execute(
            "INSERT INTO tags (name, description, group_id, kind, source,"
            " device_id, point_id, device_slave, point_name, unit, precision,"
            " warn_low, warn_high, alarm_low, alarm_high, deadband, color, enabled, expression)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (name, str(payload.get("description") or ""), group_id, kind, source,
             binding["device_id"], binding["point_id"], binding["device_slave"], binding["point_name"],
             str(payload.get("unit") or ""),
             int(payload["precision"]) if payload.get("precision") is not None else None,
             _num_or_none(payload.get("warn_low")), _num_or_none(payload.get("warn_high")),
             _num_or_none(payload.get("alarm_low")), _num_or_none(payload.get("alarm_high")),
             float(payload.get("deadband") or 0.0),
             str(payload.get("color") or "#22d3ee"),
             1 if as_bool(payload.get("enabled"), True) else 0,
             expression),
        )
        await db.commit()
    except aiosqlite.IntegrityError:
        raise HTTPException(409, f"태그 '{name}' 이미 존재")
    await state.refresh_cache()
    tag = next((t for t in state.STATE["tags"] if t["id"] == cur.lastrowid), None)
    return tags_mod.tag_public(tag, state.STATE) if tag else {"id": cur.lastrowid}


@router.patch("/api/tags/{tag_id}")
async def update_tag(tag_id: int, payload: dict):
    db = state.STATE["db"]
    if not await row_exists(db, "tags", tag_id):
        raise HTTPException(404, f"태그 {tag_id} 없음")

    # 이름을 바꾸면 그 이름을 참조하는 표현식 태그가 깨진다 → 선제적으로 차단
    if "name" in payload and payload["name"] is not None:
        new_name = str(payload["name"]).strip()
        cur = await (await db.execute("SELECT name FROM tags WHERE id=?", (tag_id,))).fetchone()
        if cur and cur[0] != new_name:
            dependents = tags_mod.find_expression_dependents(state.STATE.get("tags", []), cur[0])
            if dependents:
                raise HTTPException(
                    409,
                    f"'{cur[0]}' 을(를) 참조하는 표현식 태그가 있습니다: {', '.join(dependents)}. "
                    "해당 수식을 먼저 수정하세요.",
                )

    sets, args = [], []
    for key in ("name", "description", "unit", "color"):
        if key in payload and payload[key] is not None:
            v = str(payload[key])
            if key == "name" and not v.strip():
                raise HTTPException(400, "태그 이름은 비울 수 없습니다")
            sets.append(f"{key}=?")
            args.append(v)
    if "kind" in payload and payload["kind"] is not None:
        if payload["kind"] not in _TAG_KINDS:
            raise HTTPException(400, f"kind 는 {', '.join(_TAG_KINDS)} 중 하나여야 합니다")
        sets.append("kind=?"); args.append(payload["kind"])
    for key in ("warn_low", "warn_high", "alarm_low", "alarm_high"):
        if key in payload:
            sets.append(f"{key}=?"); args.append(_num_or_none(payload[key]))
    if "deadband" in payload:
        sets.append("deadband=?"); args.append(float(payload["deadband"] or 0))
    if "precision" in payload:
        sets.append("precision=?")
        args.append(int(payload["precision"]) if payload["precision"] is not None else None)
    if "group_id" in payload:
        gid = payload["group_id"]
        if gid is not None:
            if not await row_exists(db, "tag_groups", int(gid)):
                raise HTTPException(404, f"그룹 {gid} 없음")
            gid = int(gid)
        sets.append("group_id=?"); args.append(gid)
    if "enabled" in payload:
        sets.append("enabled=?"); args.append(1 if as_bool(payload["enabled"]) else 0)
    if "source" in payload:
        src = str(payload["source"])
        if src not in ("point", "manual", "expression"):
            raise HTTPException(400, "source 는 point | manual | expression 중 하나여야 합니다")
        sets.append("source=?"); args.append(src)
    # 수식 유효성 검증 + expression 컬럼 일관 처리 (단일 지점)
    if "expression" in payload or "source" in payload or "point_id" in payload:
        cur_row = await (await db.execute("SELECT name, source, expression FROM tags WHERE id=?", (tag_id,))).fetchone()
        eff_name = str(payload.get("name") or (cur_row[0] if cur_row else "")).strip()
        eff_source = str(payload.get("source", cur_row[1] if cur_row else "point"))
        if "expression" in payload:
            _e = payload["expression"]
            eff_expr = None if _e is None else str(_e).strip()
        else:
            eff_expr = cur_row[2] if cur_row else None
        if "point_id" in payload:
            eff_source = "point"
        if eff_source == "expression":
            if not eff_expr:
                raise HTTPException(400, "수식(expression)이 비어 있습니다")
            err = tags_mod.validate_expression(state.STATE.get("tags", []), eff_name, eff_expr)
            if err:
                raise HTTPException(400, f"수식 오류: {err}")
            sets.append("expression=?"); args.append(eff_expr)
        else:
            # 표현식 소스를 벗어나면 수식을 지운다
            sets.append("expression=?"); args.append(None)
    if "point_id" in payload:
        binding = await _resolve_point_binding(db, {"point_id": payload["point_id"]})
        sets.append("point_id=?"); args.append(binding["point_id"])
        sets.append("device_id=?"); args.append(binding["device_id"])
        sets.append("device_slave=?"); args.append(binding["device_slave"])
        sets.append("point_name=?"); args.append(binding["point_name"])
        sets.append("source=?"); args.append("point")

    if not sets:
        raise HTTPException(400, "수정할 필드가 없습니다")
    args.append(tag_id)
    try:
        await db.execute(f"UPDATE tags SET {', '.join(sets)}, updated_at=datetime('now') WHERE id=?", args)
        await db.commit()
    except aiosqlite.IntegrityError:
        raise HTTPException(409, "태그 이름이 중복됩니다")
    await state.refresh_cache()
    tag = next((t for t in state.STATE["tags"] if t["id"] == tag_id), None)
    return tags_mod.tag_public(tag, state.STATE) if tag else {"ok": True}


@router.delete("/api/tags/{tag_id}")
async def delete_tag(tag_id: int):
    db = state.STATE["db"]
    row = await (await db.execute("SELECT name FROM tags WHERE id=?", (tag_id,))).fetchone()
    if not row:
        raise HTTPException(404, f"태그 {tag_id} 없음")
    dependents = tags_mod.find_expression_dependents(state.STATE.get("tags", []), row[0])
    if dependents:
        raise HTTPException(
            409,
            f"'{row[0]}' 을(를) 참조하는 표현식 태그가 있습니다: {', '.join(dependents)}. "
            "해당 태그를 먼저 삭제/수정하세요.",
        )
    cur = await db.execute("DELETE FROM tags WHERE id=?", (tag_id,))
    if cur.rowcount == 0:
        await db.rollback()
        raise HTTPException(404, f"태그 {tag_id} 없음")
    await db.commit()
    await state.refresh_cache()
    return {"ok": True}


@router.post("/api/tags/{tag_id}/value")
async def set_tag_value(tag_id: int, payload: dict):
    if "value" not in payload:
        raise HTTPException(400, "value 가 필요합니다")
    try:
        value = float(payload["value"])
    except (TypeError, ValueError):
        raise HTTPException(400, "value 는 숫자여야 합니다")
    tag = next((t for t in state.STATE.get("tags", []) if t["id"] == tag_id), None)
    if tag is None:
        raise HTTPException(404, f"태그 {tag_id} 없음")
    if tag["source"] != "manual":
        raise HTTPException(400, "source=manual 태그만 값을 직접 설정할 수 있습니다")
    st = await tags_mod.record_manual_value(state.STATE["db"], state.STATE, tag_id, value)
    return {"ok": True, **st}


@router.get("/api/tags/{tag_id}/history")
async def tag_history(tag_id: int, limit: int = 1000, from_: float | None = None,
                      to: float | None = None, minutes: int | None = None):
    """태그 값 시계열 (프론트 트렌드 차트용).

    - ``limit``   : 최대 반환 건수 (기본 1000, 최대 5000)
    - ``from``    : 시작 epoch(초). 미지정 시 ``minutes`` 로부터 역산
    - ``to``      : 종료 epoch(초)
    - ``minutes`` : ``from`` 이 없을 때 쓰는 상대 창 (분 단위, 하위 호환)
    """
    if not await row_exists(state.STATE["db"], "tags", tag_id):
        raise HTTPException(404, f"태그 {tag_id} 없음")
    limit = max(1, min(int(limit), 5000))
    db = state.STATE["db"]

    # 시간 경계 — 저장 포맷(공백 구분)과 같은 레이아웃으로 변환해
    # SQLite 문자열 비교가 사전순 = 시간순이 되게 한다.
    if from_ is not None:
        start_ts = tags_mod.ts_from_epoch(from_)
    elif minutes is not None:
        minutes = max(1, min(int(minutes), 60 * 24 * 31))
        start_ts = tags_mod.ts_from_epoch(time.time() - minutes * 60)
    else:
        start_ts = None
    end_ts = tags_mod.ts_from_epoch(to) if to is not None else None

    sql = "SELECT ts, value, quality FROM tag_values WHERE tag_id=?"
    args: list = [tag_id]
    if start_ts is not None:
        sql += " AND ts >= ?"
        args.append(start_ts)
    if end_ts is not None:
        sql += " AND ts <= ?"
        args.append(end_ts)
    sql += " ORDER BY ts ASC LIMIT ?"
    args.append(limit)

    rows = await (await db.execute(sql, args)).fetchall()
    return {"tag_id": tag_id,
            "points": [{"ts": r[0], "value": r[1], "quality": r[2]} for r in rows]}


@router.get("/api/tags/{tag_id}/stats")
async def tag_stats(tag_id: int, window: str = "3600s"):
    """태그 값 통계 — min/max/avg/count.

    ``?window=300s|3600s|86400s`` (숫자 초 단위도 허용).
    """
    db = state.STATE["db"]
    if not await row_exists(db, "tags", tag_id):
        raise HTTPException(404, f"태그 {tag_id} 없음")
    seconds = _parse_window_seconds(window)
    row = await (await db.execute(
        "SELECT COUNT(*), MIN(value), MAX(value), AVG(value)"
        "  FROM tag_values WHERE tag_id=? AND ts >= datetime('now', 'localtime', ?)",
        (tag_id, f"-{seconds} seconds"),
    )).fetchone()
    st = state.STATE.get("tag_state", {}).get(tag_id) or {}
    return {
        "tag_id": tag_id,
        "window": seconds,
        "count": row[0] or 0,
        "min": row[1],
        "max": row[2],
        "avg": row[3],
        "last": st.get("value"),
        "alarm": st.get("alarm", "normal"),
    }



# ---------- 알람 액션 (규칙/이력) ----------

_TRIGGERS = ("alarm", "warning", "recovered", "any")
_ACTION_TYPES = ("webhook", "set_tag")


def _rule_row(r, cols):
    d = dict(zip(cols, r))
    d["enabled"] = bool(d.get("enabled"))
    return d


async def _fetch_rule(db, rule_id: int):
    cur = await db.execute(
        "SELECT r.id, r.name, r.description, r.enabled, r.tag_id, t.name AS tag_name,"
        " r.trigger, r.action_type, r.action_target, r.action_payload, r.cooldown_s,"
        " r.last_fired_at, r.last_result, r.created_at, r.updated_at"
        " FROM alarm_rules r LEFT JOIN tags t ON t.id = r.tag_id WHERE r.id = ?",
        (rule_id,),
    )
    row = await cur.fetchone()
    if not row:
        return None
    d = dict(zip([c[0] for c in cur.description], row))
    d["enabled"] = bool(d["enabled"])
    return d


def _validate_rule_payload(payload: dict, partial: bool = False) -> dict:
    """규칙 페이로드 검증. partial=True 이면 제공된 필드만 검사한다."""
    out: dict = {}

    def _need(key):
        return (not partial) or key in payload

    if _need("name"):
        name = str(payload.get("name") or "").strip()
        if not name:
            raise HTTPException(400, "규칙 이름이 필요합니다")
        out["name"] = name
    if "description" in payload or not partial:
        out["description"] = str(payload.get("description") or "")
    if "enabled" in payload:
        out["enabled"] = 1 if as_bool(payload.get("enabled"), True) else 0
    if _need("tag_id"):
        try:
            out["tag_id"] = int(payload.get("tag_id"))
        except (TypeError, ValueError):
            raise HTTPException(400, "tag_id 는 정수여야 합니다")
    if _need("trigger"):
        trig = str(payload.get("trigger") or "")
        if trig not in _TRIGGERS:
            raise HTTPException(400, f"trigger 는 {', '.join(_TRIGGERS)} 중 하나여야 합니다")
        out["trigger"] = trig
    if _need("action_type"):
        at = str(payload.get("action_type") or "")
        if at not in _ACTION_TYPES:
            raise HTTPException(400, f"action_type 은 {', '.join(_ACTION_TYPES)} 중 하나여야 합니다")
        out["action_type"] = at
    if _need("action_target"):
        out["action_target"] = str(payload.get("action_target") or "").strip()
        if not out["action_target"]:
            raise HTTPException(400, "action_target 가 필요합니다")
    if "action_payload" in payload or not partial:
        v = payload.get("action_payload")
        out["action_payload"] = None if v is None else str(v)
    if "cooldown_s" in payload or not partial:
        try:
            cd = int(payload.get("cooldown_s", 60))
        except (TypeError, ValueError):
            raise HTTPException(400, "cooldown_s 는 정수(초)여야 합니다")
        if cd < 0:
            raise HTTPException(400, "cooldown_s 는 0 이상이어야 합니다")
        out["cooldown_s"] = cd
    return out


async def _check_rule_semantics(db, data: dict, existing: dict | None = None) -> None:
    """태그 존재·액션별 대상 유효성 검사 (생성/수정 공통)."""
    tag_id = data.get("tag_id", existing["tag_id"] if existing else None)
    action_type = data.get("action_type", existing["action_type"] if existing else None)
    target = data.get("action_target", existing["action_target"] if existing else None)
    payload_val = data.get("action_payload", existing.get("action_payload") if existing else None)

    if tag_id is not None:
        row = await (await db.execute("SELECT id FROM tags WHERE id=?", (tag_id,))).fetchone()
        if not row:
            raise HTTPException(404, f"태그 {tag_id} 없음")

    if action_type == "webhook":
        parsed = urlparse(str(target or ""))
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise HTTPException(400, "webhook URL 은 http:// 또는 https:// 로 시작해야 합니다")
    elif action_type == "set_tag":
        try:
            tid = int(target)
        except (TypeError, ValueError):
            raise HTTPException(400, "set_tag 대상은 태그 id(정수)여야 합니다")
        row = await (await db.execute(
            "SELECT id, name, source FROM tags WHERE id=?", (tid,))).fetchone()
        if not row:
            raise HTTPException(404, f"대상 태그 {tid} 없음")
        if row[2] != "manual":
            raise HTTPException(400, f"대상 태그 '{row[1]}' 은(는) 수동 입력 태그가 아닙니다")
        if tag_id is not None and int(tag_id) == tid:
            raise HTTPException(400, "규칙의 소스 태그와 같은 태그에는 쓸 수 없습니다")
        try:
            float(str(payload_val if payload_val is not None else "1").strip())
        except ValueError:
            raise HTTPException(400, "action_payload 는 숫자여야 합니다 (set_tag 값)")


@router.get("/api/alarm-rules")
async def list_alarm_rules():
    db = state.STATE["db"]
    cur = await db.execute(
        "SELECT r.id, r.name, r.description, r.enabled, r.tag_id, t.name AS tag_name,"
        " r.trigger, r.action_type, r.action_target, r.action_payload, r.cooldown_s,"
        " r.last_fired_at, r.last_result, r.created_at, r.updated_at"
        " FROM alarm_rules r LEFT JOIN tags t ON t.id = r.tag_id"
        " ORDER BY r.id"
    )
    cols = [c[0] for c in cur.description]
    rows = await cur.fetchall()
    rules = []
    for r in rows:
        d = dict(zip(cols, r))
        d["enabled"] = bool(d["enabled"])
        rules.append(d)
    return {"rules": rules}


@router.post("/api/alarm-rules")
async def create_alarm_rule(payload: dict):
    data = _validate_rule_payload(payload, partial=False)
    db = state.STATE["db"]
    await _check_rule_semantics(db, data)
    try:
        cur = await db.execute(
            "INSERT INTO alarm_rules (name, description, enabled, tag_id, trigger,"
            " action_type, action_target, action_payload, cooldown_s)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (data["name"], data.get("description", ""), data.get("enabled", 1),
             data["tag_id"], data["trigger"], data["action_type"],
             data["action_target"], data.get("action_payload"), data.get("cooldown_s", 60)),
        )
        await db.commit()
    except aiosqlite.IntegrityError:
        await db.rollback()
        raise HTTPException(409, f"규칙 이름 '{data['name']}' 이(가) 이미 존재합니다")
    return await _fetch_rule(db, cur.lastrowid)


@router.patch("/api/alarm-rules/{rule_id}")
async def update_alarm_rule(rule_id: int, payload: dict):
    db = state.STATE["db"]
    existing = await _fetch_rule(db, rule_id)
    if not existing:
        raise HTTPException(404, f"규칙 {rule_id} 없음")
    data = _validate_rule_payload(payload, partial=True)
    if not data:
        return existing
    merged = {**existing, **data}
    await _check_rule_semantics(db, data, existing)
    sets = ", ".join(f"{k}=?" for k in data)
    params = list(data.values()) + [rule_id]
    try:
        await db.execute(
            f"UPDATE alarm_rules SET {sets}, updated_at=datetime('now') WHERE id=?", params)
        await db.commit()
    except aiosqlite.IntegrityError:
        await db.rollback()
        raise HTTPException(409, f"규칙 이름 '{data.get('name')}' 이(가) 이미 존재합니다")
    return await _fetch_rule(db, rule_id)


@router.delete("/api/alarm-rules/{rule_id}")
async def delete_alarm_rule(rule_id: int):
    db = state.STATE["db"]
    cur = await db.execute("DELETE FROM alarm_rules WHERE id=?", (rule_id,))
    if cur.rowcount == 0:
        await db.rollback()
        raise HTTPException(404, f"규칙 {rule_id} 없음")
    await db.commit()
    # 런타임 쿨다운 키도 정리
    state.STATE.get("alarm_rule_fired", {}).pop(rule_id, None)
    return {"ok": True}


@router.post("/api/alarm-rules/{rule_id}/test")
async def test_alarm_rule(rule_id: int):
    db = state.STATE["db"]
    try:
        result = await alarms_mod.fire_rule_now(db, state.STATE, rule_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc).strip("'"))
    return {"ok": not result.startswith("error"), "result": result}


@router.get("/api/alarm-events")
async def list_alarm_events(limit: int = 200, tag_id: int | None = None):
    limit = max(1, min(int(limit), 1000))
    db = state.STATE["db"]
    sql = "SELECT id, ts, tag_id, tag_name, from_alarm, to_alarm, value FROM alarm_events"
    args: list = []
    if tag_id is not None:
        sql += " WHERE tag_id = ?"
        args.append(tag_id)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    rows = await (await db.execute(sql, args)).fetchall()
    return {"events": [
        {"id": r[0], "ts": r[1], "tag_id": r[2], "tag_name": r[3],
         "from_alarm": r[4], "to_alarm": r[5], "value": r[6]} for r in rows
    ]}


@router.get("/api/alarm-actions")
async def list_alarm_actions(limit: int = 200, rule_id: int | None = None):
    limit = max(1, min(int(limit), 1000))
    db = state.STATE["db"]
    sql = ("SELECT id, ts, rule_id, rule_name, tag_id, tag_name, action_type, target, result, test"
           " FROM alarm_actions")
    args: list = []
    if rule_id is not None:
        sql += " WHERE rule_id = ?"
        args.append(rule_id)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    rows = await (await db.execute(sql, args)).fetchall()
    return {"actions": [
        {"id": r[0], "ts": r[1], "rule_id": r[2], "rule_name": r[3], "tag_id": r[4],
         "tag_name": r[5], "action_type": r[6], "target": r[7], "result": r[8], "test": bool(r[9])}
        for r in rows
    ]}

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
