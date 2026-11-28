"""SQLite 스키마 정의 및 데이터셋 기반 시드.

기기·포인트·관계 시드는 더 이상 이 모듈에 하드코딩하지 않는다.
``app/datasets/`` 패키지의 프로파일(factory/water/building/blank) 정의가
유일한 소스이며, 이 모듈은 그 정의를 DB 행으로 옮기는 역할만 한다.

``FIELDMON_SEED_DATASET`` 환경변수로 **최초 부팅** 시 심을 데이터셋을 고를 수 있다
(기본값 ``factory``).
"""

from __future__ import annotations

import aiosqlite

from .datasets import DEFAULT_DATASET_ID, get_dataset, list_datasets
from .datasets.base import Dataset

SCHEMA = """
CREATE TABLE IF NOT EXISTS serial_configs (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    port TEXT NOT NULL DEFAULT '/dev/ttyUSB0',
    baudrate INTEGER NOT NULL DEFAULT 115200,
    data_bits INTEGER NOT NULL DEFAULT 8,
    parity TEXT NOT NULL DEFAULT 'N',      -- N/E/O
    stop_bits INTEGER NOT NULL DEFAULT 1,
    frame_timeout_ms INTEGER NOT NULL DEFAULT 50,
    simulator INTEGER NOT NULL DEFAULT 1,  -- 1 = 시뮬레이터 모드
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    protocol TEXT NOT NULL DEFAULT 'fieldmon',     -- fieldmon | modbus_rtu | modbus_tcp
    tcp_host TEXT NOT NULL DEFAULT '127.0.0.1',    -- modbus_tcp 대상 (게이트웨이)
    tcp_port INTEGER NOT NULL DEFAULT 502,
    poll_interval_ms INTEGER NOT NULL DEFAULT 1000, -- 폴링 마스터 주기
    response_timeout_ms INTEGER NOT NULL DEFAULT 500
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slave_address INTEGER NOT NULL UNIQUE CHECK (slave_address BETWEEN 1 AND 247),
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    pos_x REAL NOT NULL DEFAULT 0.0,
    pos_y REAL NOT NULL DEFAULT 0.0,
    pos_z REAL NOT NULL DEFAULT 0.0,
    mesh_id TEXT DEFAULT 'box',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    mb_function INTEGER NOT NULL DEFAULT 3,        -- Modbus 폴링 기능 코드 (1/2/3/4)
    mb_start INTEGER NOT NULL DEFAULT 0,           -- 폴링 시작 주소
    mb_count INTEGER                               -- 폴링 개수 (NULL = 포인트 정의로 자동 계산)
);

CREATE TABLE IF NOT EXISTS data_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    byte_index INTEGER NOT NULL,
    byte_length INTEGER NOT NULL,
    data_type TEXT NOT NULL,               -- INT16, UINT16, UINT32, FLOAT32, BIT
    scale REAL NOT NULL DEFAULT 1.0,
    unit TEXT DEFAULT '',
    alarm_min REAL,
    alarm_max REAL,
    byte_order TEXT NOT NULL DEFAULT 'DCBA',       -- ABCD | CDAB | BADC | DCBA (리틀 엔디언)
    bit_index INTEGER                              -- 지정 시 정수 값의 해당 비트만 0/1 로 읽는다
);
CREATE INDEX IF NOT EXISTS idx_points_device ON data_points(device_id);

CREATE TABLE IF NOT EXISTS data_relations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_point_id INTEGER NOT NULL REFERENCES data_points(id) ON DELETE CASCADE,
    target_point_id INTEGER NOT NULL REFERENCES data_points(id) ON DELETE CASCADE,
    condition_op TEXT NOT NULL CHECK (condition_op IN ('>','<','>=','<=','==','!=')),
    threshold REAL NOT NULL,
    description TEXT DEFAULT '',
    color TEXT NOT NULL DEFAULT '#22d3ee'
);

CREATE TABLE IF NOT EXISTS telemetry_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    device_id INTEGER REFERENCES devices(id) ON DELETE SET NULL,
    raw_hex TEXT NOT NULL,
    parsed TEXT NOT NULL DEFAULT '{}'      -- JSON: [{point_id, name, value, unit, alarm}]
);
CREATE INDEX IF NOT EXISTS idx_logs_ts ON telemetry_logs(id DESC);

-- SCADA 스타일 태그 — 태그 그룹/정의/이력
CREATE TABLE IF NOT EXISTS tag_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#22d3ee',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    group_id INTEGER REFERENCES tag_groups(id) ON DELETE SET NULL,
    kind TEXT NOT NULL DEFAULT 'analog' CHECK (kind IN ('analog','digital','string')),
    source TEXT NOT NULL DEFAULT 'point',          -- 'point' | 'manual' | 'expression'
    expression TEXT,                               -- source='expression' 일 때 수식
    device_id INTEGER REFERENCES devices(id) ON DELETE SET NULL,
    point_id INTEGER REFERENCES data_points(id) ON DELETE SET NULL,
    device_slave INTEGER,                          -- 재바인딩용 비정규화 (데이터셋 전환 시 ID가 바뀌므로)
    point_name TEXT,
    unit TEXT NOT NULL DEFAULT '',
    precision INTEGER,
    warn_low REAL, warn_high REAL,
    alarm_low REAL, alarm_high REAL,
    deadband REAL NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT '#22d3ee',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_tags_point ON tags(device_slave, point_name);
CREATE INDEX IF NOT EXISTS idx_tags_group ON tags(group_id);

CREATE TABLE IF NOT EXISTS tag_values (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    ts TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    value REAL,
    value_text TEXT,
    quality TEXT NOT NULL DEFAULT 'good'           -- good | unbound | bad
);
CREATE INDEX IF NOT EXISTS idx_tag_values_tag_ts ON tag_values(tag_id, ts DESC);

-- 앱 전역 설정 (현재 활성 데이터셋 등) — key/value 저장소
CREATE TABLE IF NOT EXISTS alarm_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    trigger TEXT NOT NULL CHECK (trigger IN ('alarm','warning','recovered','any')),
    action_type TEXT NOT NULL CHECK (action_type IN ('webhook','set_tag')),
    action_target TEXT NOT NULL,           -- webhook: URL / set_tag: 대상 태그 id(문자열)
    action_payload TEXT,                   -- set_tag: 쓸 값(숫자 문자열), webhook: (미사용)
    cooldown_s INTEGER NOT NULL DEFAULT 60,
    last_fired_at TEXT,
    last_result TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_alarm_rules_tag ON alarm_rules(tag_id);

CREATE TABLE IF NOT EXISTS alarm_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    tag_id INTEGER,
    tag_name TEXT NOT NULL DEFAULT '',
    from_alarm TEXT NOT NULL,
    to_alarm TEXT NOT NULL,
    value REAL
);
CREATE INDEX IF NOT EXISTS idx_alarm_events_ts ON alarm_events(ts DESC);
CREATE INDEX IF NOT EXISTS idx_alarm_events_tag ON alarm_events(tag_id);

CREATE TABLE IF NOT EXISTS alarm_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    rule_id INTEGER,
    rule_name TEXT NOT NULL DEFAULT '',
    tag_id INTEGER,
    tag_name TEXT NOT NULL DEFAULT '',
    action_type TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL,
    test INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_alarm_actions_ts ON alarm_actions(ts DESC);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# 설정 저장소 키 — 현재 활성 데이터셋 id
SETTING_DATASET = "dataset"

SEED_SQL = [
    ("INSERT INTO serial_configs (id, port, baudrate, data_bits, parity, stop_bits, frame_timeout_ms, simulator)"
     " VALUES (1, '/dev/ttyUSB0', 115200, 8, 'N', 1, 50, 1)"
     " ON CONFLICT(id) DO NOTHING"),
]


async def create_schema(db):
    await db.executescript(SCHEMA)
    await db.commit()
    await migrate_tags_expression(db)
    await migrate_tag_value_timestamps(db)
    await migrate_protocol_columns(db)


# ------------------------------------------------------------------
# 마이그레이션
# ------------------------------------------------------------------

async def migrate_tags_expression(db) -> bool:
    """``tags.expression`` 컬럼이 없으면 추가한다 (source='expression' 태그용)."""
    row = await (await db.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='tags'"
    )).fetchone()
    if not row or row[0] == 0:
        return False
    cols = await (await db.execute("PRAGMA table_info(tags)")).fetchall()
    if any(c[1] == "expression" for c in cols):
        return False
    await db.execute("ALTER TABLE tags ADD COLUMN expression TEXT")
    await db.commit()
    print("[migrate] tags.expression 컬럼 추가", flush=True)
    return True


#: 프로토콜 일반화(Modbus·바이트 순서·비트)로 추가된 컬럼 — 기존 DB 에 없으면 추가한다.
#: 기본값이 기존 동작과 같아서 마이그레이션 후에도 수신 결과가 바뀌지 않는다
#: (byte_order 기본 DCBA = 기존 리틀 엔디언, protocol 기본 fieldmon = 기존 수동 수신).
PROTOCOL_COLUMNS = {
    "serial_configs": {
        "protocol": "TEXT NOT NULL DEFAULT 'fieldmon'",
        "tcp_host": "TEXT NOT NULL DEFAULT '127.0.0.1'",
        "tcp_port": "INTEGER NOT NULL DEFAULT 502",
        "poll_interval_ms": "INTEGER NOT NULL DEFAULT 1000",
        "response_timeout_ms": "INTEGER NOT NULL DEFAULT 500",
    },
    "devices": {
        "mb_function": "INTEGER NOT NULL DEFAULT 3",
        "mb_start": "INTEGER NOT NULL DEFAULT 0",
        "mb_count": "INTEGER",
    },
    "data_points": {
        "byte_order": "TEXT NOT NULL DEFAULT 'DCBA'",
        "bit_index": "INTEGER",
    },
}


async def migrate_protocol_columns(db) -> list[str]:
    """누락된 프로토콜 관련 컬럼을 추가한다. 추가한 ``table.column`` 목록을 반환."""
    added: list[str] = []
    for table, columns in PROTOCOL_COLUMNS.items():
        existing = {c[1] for c in await (await db.execute(f"PRAGMA table_info({table})")).fetchall()}
        for name, ddl in columns.items():
            if name not in existing:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                added.append(f"{table}.{name}")
    if added:
        await db.commit()
        print(f"[migrate] 컬럼 추가: {', '.join(added)}", flush=True)
    return added


#: tag_values.ts 옛 포맷 — ISO 'T' 구분자.
#: SQLite ``datetime()`` 출력(공백 구분)과 사전순 비교가 어긋나 시간 창
#: 필터(history/stats)가 같은 날짜의 모든 행을 통과시켜 버린다.
OLD_TAG_TS_MARKER = "%T%"


async def migrate_tag_value_timestamps(db) -> int:
    """``tag_values.ts`` 의 옛 'T' 구분자 포맷을 공백 구분으로 정규화한다.

    ``YYYY-MM-DDTHH:MM:SS.mmm`` → ``YYYY-MM-DD HH:MM:SS.mmm``

    변환된 행 수를 반환한다. 이미 정규화된 DB 에서는 0을 반환하며,
    테이블이 아직 없으면 아무 것도 하지 않는다 (최초 부팅은 시드가 만든다).
    """
    row = await (await db.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='tag_values'"
    )).fetchone()
    if not row or row[0] == 0:
        return 0
    cur = await db.execute(
        "UPDATE tag_values SET ts = REPLACE(ts, 'T', ' ') WHERE ts LIKE ?",
        (OLD_TAG_TS_MARKER,),
    )
    if cur.rowcount:
        await db.commit()
        print(f"[migrate] tag_values.ts 정규화: {cur.rowcount}건 (T 구분자 → 공백)", flush=True)
    return cur.rowcount or 0


# ------------------------------------------------------------------
# 설정 저장소
# ------------------------------------------------------------------

async def get_setting(db, key: str, default: str | None = None) -> str | None:
    """설정 값 조회. 없으면 default."""
    row = await (await db.execute("SELECT value FROM app_settings WHERE key=?", (key,))).fetchone()
    return row[0] if row else default


async def set_setting(db, key: str, value: str) -> None:
    """설정 값 저장 (UPSERT)."""
    await db.execute(
        "INSERT INTO app_settings (key, value) VALUES (?,?)"
        " ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now')",
        (key, str(value)),
    )
    await db.commit()


# ------------------------------------------------------------------
# 시드
# ------------------------------------------------------------------

async def seed_sample_tags(db, dataset) -> int:
    """데이터셋에 정의된 샘플 태그를 '데모 태그' 그룹으로 심는다. 심은 수 반환."""
    ds_tags = getattr(dataset, "tags", ())
    if not ds_tags:
        return 0
    row = await (await db.execute(
        "SELECT id FROM tag_groups WHERE name='데모 태그'")).fetchone()
    if row:
        group_id = row[0]
    else:
        cur = await db.execute(
            "INSERT INTO tag_groups (name, description, color) VALUES (?,?,?)",
            ("데모 태그", "데이터셋에 포함된 샘플 태그 — 자유롭게 수정/삭제 가능", "#22d3ee"),
        )
        group_id = cur.lastrowid
    dev_ids = {r[1]: r[0] for r in await (await db.execute(
        "SELECT id, slave_address FROM devices")).fetchall()}
    point_rows = await (await db.execute(
        "SELECT dp.id, d.slave_address, dp.name FROM data_points dp JOIN devices d ON d.id = dp.device_id")).fetchall()
    point_ids = {(r[1], r[2]): r[0] for r in point_rows}
    inserted = 0
    for t in ds_tags:
        if t.get("source") == "expression":
            await db.execute(
                "INSERT INTO tags (name, description, group_id, kind, source, expression,"
                " unit, warn_low, warn_high, alarm_low, alarm_high, deadband, color)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (t["name"], t.get("description", ""), group_id, t.get("kind", "analog"),
                 "expression", t.get("expression"), t.get("unit", ""),
                 t.get("warn_low"), t.get("warn_high"), t.get("alarm_low"), t.get("alarm_high"),
                 t.get("deadband", 0.0), t.get("color", "#22d3ee")),
            )
            inserted += 1
            continue
        pid = point_ids.get((t["slave_address"], t["point_name"]))
        if pid is None:
            continue
        await db.execute(
            "INSERT INTO tags (name, description, group_id, kind, source, device_id, point_id,"
            " device_slave, point_name, unit, warn_low, warn_high, alarm_low, alarm_high,"
            " deadband, color)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (t["name"], t.get("description", ""), group_id, t.get("kind", "analog"), "point",
             dev_ids.get(t["slave_address"]), pid,
             t["slave_address"], t["point_name"], t.get("unit", ""),
             t.get("warn_low"), t.get("warn_high"), t.get("alarm_low"), t.get("alarm_high"),
             t.get("deadband", 0.0), t.get("color", "#22d3ee")),
        )
        inserted += 1
    return inserted


async def ensure_sample_tags(db) -> int:
    """기존 DB 중 tags 가 비어 있으면 현재 활성 프로파일의 샘플 태그를 심는다."""
    row = await (await db.execute("SELECT COUNT(*) FROM tags")).fetchone()
    if row and row[0] > 0:
        return 0
    current = await get_setting(db, SETTING_DATASET) or DEFAULT_DATASET_ID
    ds = get_dataset(current)
    if ds is None or not getattr(ds, "tags", ()):
        return 0
    return await seed_sample_tags(db, ds)


async def seed_dataset(db, dataset: Dataset) -> None:
    """데이터셋 정의대로 기기·포인트·관계를 DB에 넣는다.

    기존 행을 지우지 않는다 — 초기화는 :func:`reset_and_seed` 가 담당한다.
    """
    for dev in dataset.devices:
        await db.execute(
            "INSERT INTO devices (slave_address, name, description, pos_x, pos_y, pos_z, mesh_id,"
            " mb_function, mb_start, mb_count)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (dev.slave_address, dev.name, dev.description,
             dev.pos_x, dev.pos_y, dev.pos_z, dev.mesh_id,
             dev.mb_function, dev.mb_start, dev.mb_count),
        )

    # (slave, 포인트명) → data_points.id — 관계 연결에 쓴다
    point_ids: dict[tuple[int, str], int] = {}
    for slave, points in dataset.points.items():
        row = await (await db.execute(
            "SELECT id FROM devices WHERE slave_address=?", (slave,))).fetchone()
        if not row:
            continue
        device_id = row[0]
        for p in points:
            cur = await db.execute(
                "INSERT INTO data_points (device_id, name, byte_index, byte_length, data_type, scale, unit,"
                " alarm_min, alarm_max, byte_order, bit_index)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (device_id, p.name, p.byte_index, p.byte_length, p.data_type,
                 p.scale, p.unit, p.alarm_min, p.alarm_max, p.byte_order, p.bit_index),
            )
            point_ids[(slave, p.name)] = cur.lastrowid

    for rel in dataset.relations:
        src = point_ids.get((rel.source_slave, rel.source_point))
        tgt = point_ids.get((rel.target_slave, rel.target_point))
        if src is None or tgt is None:
            continue
        await db.execute(
            "INSERT INTO data_relations (source_point_id, target_point_id, condition_op, threshold, description, color)"
            " VALUES (?,?,?,?,?,?)",
            (src, tgt, rel.condition_op, rel.threshold, rel.description, rel.color),
        )

    await seed_sample_tags(db, dataset)


async def seed_if_empty(db, dataset: str = DEFAULT_DATASET_ID) -> bool:
    """최초 부팅에만 지정 데이터셋을 심는다.

    - 활성 데이터셋 설정이 이미 있으면 건드리지 않는다.
      (``blank`` 프로파일은 기기가 0건이라 매번 다시 심으면 안 된다)
    - 설정이 없고 기기도 없으면 최초 부팅 → ``dataset`` 프로파일을 심는다.
    - 설정이 없는데 기기가 있으면 구버전 DB → 기기 시그니처로 프로파일을 추정한다.

    심었으면 활성 데이터셋 설정을 함께 기록한다.
    """
    stored = await get_setting(db, SETTING_DATASET)
    row = await (await db.execute("SELECT COUNT(*) FROM devices")).fetchone()
    seeded = False

    if stored and get_dataset(stored):
        # 이미 명시적으로 선택된 프로파일이 있다 — 사용자의 선택을 존중한다.
        pass
    elif row and row[0] == 0:
        ds = get_dataset(dataset) or get_dataset(DEFAULT_DATASET_ID)
        if ds is None:
            raise ValueError(f"알 수 없는 데이터셋: {dataset}")
        await seed_dataset(db, ds)
        await set_setting(db, SETTING_DATASET, ds.id)
        seeded = True
    else:
        # 구버전 DB (설정 없음 + 기기 있음) → 프로파일 추정해 기록만 한다
        inferred = await infer_dataset(db)
        if get_dataset(inferred):
            await set_setting(db, SETTING_DATASET, inferred)

    await db.executescript(";\n".join(SEED_SQL))
    await db.commit()
    return seeded


async def reset_and_seed(db, dataset: Dataset) -> None:
    """전체 초기화(텔레메트리 포함) 후 지정 데이터셋을 심는다.

    ``blank`` 프로파일은 기기·포인트·관계가 0건이라 아무것도 심지 않는다.
    AUTOINCREMENT 카운터까지 되돌려 id 재현성을 보장한다.
    """
    for table in ("tag_values", "tags", "tag_groups",
                  "telemetry_logs", "data_relations", "data_points", "devices"):
        await db.execute(f"DELETE FROM {table}")
    try:
        await db.execute(
            "DELETE FROM sqlite_sequence WHERE name IN"
            " ('devices','data_points','data_relations','telemetry_logs',"
            "  'tags','tag_groups','tag_values')"
        )
    except aiosqlite.OperationalError:
        pass  # 아직 AUTOINCREMENT 카운터가 없는 빈 DB
    await seed_dataset(db, dataset)
    await set_setting(db, SETTING_DATASET, dataset.id)
    await db.executescript(";\n".join(SEED_SQL))
    await db.commit()


async def infer_dataset(db) -> str:
    """현재 DB 내용에서 활성 데이터셋을 추정한다.

    설정 저장소에 기록이 없는 구버전 DB용 폴백 — 기기 (슬레이브, 이름) 조합이
    어떤 프로파일과 일치하는지 확인한다. 아무것도 맞지 않으면 기본값.
    """
    rows = await (await db.execute("SELECT slave_address, name FROM devices")).fetchall()
    if not rows:
        return DEFAULT_DATASET_ID
    signature = {(int(r[0]), r[1]) for r in rows}
    for ds in list_datasets():
        expected = {(d.slave_address, d.name) for d in ds.devices}
        if expected == signature:
            return ds.id
    return DEFAULT_DATASET_ID


async def resolve_current_dataset(db, fallback: str = DEFAULT_DATASET_ID) -> str:
    """활성 데이터셋 id 를 확정한다 (설정 → 추정 → 폴백 순)."""
    stored = await get_setting(db, SETTING_DATASET)
    if stored and get_dataset(stored):
        return stored
    inferred = await infer_dataset(db)
    resolved = inferred if get_dataset(inferred) else fallback
    if get_dataset(resolved):
        await set_setting(db, SETTING_DATASET, resolved)
    return resolved
