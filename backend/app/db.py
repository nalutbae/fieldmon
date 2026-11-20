"""SQLite 스키마 정의 및 초기 시드 데이터 (공장 설비 테마)."""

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
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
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
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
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
    alarm_max REAL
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
"""

# (name, description, slave, pos) — 공장 설비 테마
SEED_DEVICES = [
    (1, "사출성형 펌프 A", "유압 펌프 본체, 1구역", 0.0, 0.0, 0.0),
    (2, "냉각팬 1호기", "콘덴서 측 축류 팬", 4.0, 0.0, 0.0),
    (3, "공기 컴프레서 A", "에어 콤프레서, 건조기 전단", 8.0, 0.0, 0.0),
    (4, "컨베이어 드라이브", "포장 라인 메인 구동모터", 0.0, 4.0, 0.0),
    (5, "보일러 본체", "증기 발생기, 3톤급", 4.0, 4.0, 0.0),
    (6, "공조기 HVAC-1", "작업장 급배기 유닛", 8.0, 4.0, 0.0),
    (7, "자가용 발전기", "비상 발전 2호기", 0.0, 8.0, 0.0),
    (8, "진공 포장기", "진공 실링 머신", 4.0, 8.0, 0.0),
    (9, "칠러 CH-1", "PROCESS 냉각수 냉동기", 8.0, 8.0, 0.0),
    (10, "메인 배전반", "저압 메인 분전반", 12.0, 4.0, 0.0),
]

# (device_slave, [(name, byte_index, byte_len, data_type, scale, unit, alarm_min, alarm_max), ...])
SEED_POINTS = [
    (1, [
        ("토출 압력", 0, 2, "UINT16", 0.1, "bar", 1.0, 25.0),
        ("베어링 온도", 2, 2, "INT16", 0.1, "°C", None, 85.0),
        ("모터 전류", 4, 2, "UINT16", 0.1, "A", None, 60.0),
    ]),
    (2, [
        ("팬 RPM", 0, 2, "UINT16", 1.0, "rpm", 200.0, 1500.0),
        ("진동", 2, 1, "UINT8", 0.1, "mm/s", None, 6.0),
    ]),
    (3, [
        ("토출 압력", 0, 2, "UINT16", 0.1, "bar", 4.0, 10.5),
        ("토출 온도", 2, 2, "INT16", 0.1, "°C", None, 110.0),
    ]),
    (4, [
        ("컨베이어 속도", 0, 2, "UINT16", 0.01, "m/s", 0.5, 2.5),
        ("적재 하중", 2, 2, "UINT16", 1.0, "%", None, 85.0),
    ]),
    (5, [
        ("증기 압력", 0, 2, "UINT16", 0.01, "MPa", 0.6, 1.0),
        ("수위", 2, 2, "UINT16", 0.1, "%", 30.0, 90.0),
        ("드럼 온도", 4, 2, "INT16", 0.1, "°C", None, 190.0),
    ]),
    (6, [
        ("배기 온도", 0, 2, "INT16", 0.1, "°C", 10.0, 45.0),
        ("풍량", 2, 2, "UINT16", 10.0, "m³/h", 800.0, None),
    ]),
    (7, [
        ("수전력", 0, 4, "FLOAT32", 0.001, "kW", None, 900.0),
        ("주파수", 4, 2, "UINT16", 0.01, "Hz", 59.5, 60.5),
    ]),
    (8, [
        ("진공도", 0, 2, "INT16", -0.1, "kPa", None, -80.0),
        ("사이클 카운트", 2, 2, "UINT16", 1.0, "회", None, None),
    ]),
    (9, [
        ("냉수 입구", 0, 2, "INT16", 0.1, "°C", None, 24.0),
        ("냉수 출구", 2, 2, "INT16", 0.1, "°C", None, 10.0),
    ]),
    (10, [
        ("메인 전류", 0, 2, "UINT16", 0.1, "A", None, 500.0),
        ("유효 전력", 2, 4, "FLOAT32", 0.001, "kW", None, 350.0),
    ]),
]

# 관계(Relations) — (source_device_slave, source_point_name, target_device_slave, target_point_name, op, threshold, description, color)
SEED_RELATIONS = [
    (1, "베어링 온도", 2, "팬 RPM", ">", 75.0, "펌프 과열 시 냉각팬 가동", "#22d3ee"),
    (3, "토출 압력", 2, "팬 RPM", ">", 9.0, "컴프레서 고압 → 냉각팬 가동", "#f59e0b"),
    (5, "드럼 온도", 1, "토출 압력", ">", 175.0, "보일러 과열 → 펌프 가압 경고", "#ef4444"),
    (10, "메인 전류", 7, "수전력", ">", 420.0, "배전반 과부하 → 발전기 부하 감시", "#a78bfa"),
]


SEED_SQL = [
    ("INSERT INTO serial_configs (id, port, baudrate, data_bits, parity, stop_bits, frame_timeout_ms, simulator)"
     " VALUES (1, '/dev/ttyUSB0', 115200, 8, 'N', 1, 50, 1)"
     " ON CONFLICT(id) DO NOTHING"),
]


async def create_schema(db):
    await db.executescript(SCHEMA)
    await db.commit()


async def seed_if_empty(db):
    row = await (await db.execute("SELECT COUNT(*) FROM devices")).fetchone()
    if row and row[0] == 0:
        for slave, name, desc, x, y, z in SEED_DEVICES:
            await db.execute(
                "INSERT INTO devices (slave_address, name, description, pos_x, pos_y, pos_z, mesh_id)"
                " VALUES (?,?,?,?,?,?, 'box')",
                (slave, name, desc, x, y, z),
            )
        for slave, _, _, _, _, _ in SEED_DEVICES:
            cur = await db.execute("SELECT id FROM devices WHERE slave_address=?", (slave,))
            dev = (await cur.fetchone())[0]
            for name, bi, blen, dtype, scale, unit, amin, amax in dict(SEED_POINTS).get(slave, []):
                await db.execute(
                    "INSERT INTO data_points (device_id, name, byte_index, byte_length, data_type, scale, unit, alarm_min, alarm_max)"
                    " VALUES (?,?,?,?,?,?,?,?,?)",
                    (dev, name, bi, blen, dtype, scale, unit, amin, amax),
                )
        # relations
        for s_slave, s_name, t_slave, t_name, op, th, desc, color in SEED_RELATIONS:
            srow = await (await db.execute(
                "SELECT dp.id FROM data_points dp JOIN devices d ON d.id=dp.device_id "
                "WHERE d.slave_address=? AND dp.name=?", (s_slave, s_name))).fetchone()
            trow = await (await db.execute(
                "SELECT dp.id FROM data_points dp JOIN devices d ON d.id=dp.device_id "
                "WHERE d.slave_address=? AND dp.name=?", (t_slave, t_name))).fetchone()
            if srow and trow:
                await db.execute(
                    "INSERT INTO data_relations (source_point_id, target_point_id, condition_op, threshold, description, color)"
                    " VALUES (?,?,?,?,?,?)",
                    (srow[0], trow[0], op, th, desc, color),
                )
    await db.executescript(";\n".join(SEED_SQL))
    await db.commit()
