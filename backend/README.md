# FieldMon 백엔드 (FastAPI + 필드버스 시뮬레이터)

산업용 필드버스(RS-485 / RS-232 / EtherCAT 확장 가능) 통합 모니터링 백엔드.
SQLite 저장 + REST API + WebSocket 실시간 스냅샷 + 10대 공장 설비 시뮬레이터를 포함한다.

> 프로젝트 전체(프론트엔드 포함) 문서는 저장소 루트의 `README.md` 를 참고한다.

---

## 1. 빠른 시작

```bash
cd backend

# 1) 가상환경 생성 및 의존성 설치
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

# 2) 서버 기동
uvicorn app.main:app --host 127.0.0.1 --port 8710
```

기동하면 자동으로 스키마를 만들고 시드 데이터(기기 10대 / 포인트 22개 / 관계 4개)를 넣는다.
DB 파일은 `backend/data/fieldmon.db` 에 생성되며 git 대상이 아니다.

```bash
# 헬스체크
curl http://127.0.0.1:8710/api/health
# → {"ok":true,"service":"fieldmon","uptime_s":3.1}
```

| 환경 | 명령 |
|---|---|
| 개발(기본) | `uvicorn app.main:app --host 127.0.0.1 --port 8710` |
| 자동 리로드 | `uvicorn app.main:app --host 127.0.0.1 --port 8710 --reload` |
| DB 위치 변경 | `FIELDMON_DATA_DIR=/tmp/fieldmon uvicorn app.main:app --port 8710` |

프론트엔드(Vite dev 5173)에서 호출할 때 CORS는 `localhost:5173` / `127.0.0.1:5173` 로 열려 있다.
다른 오리진이 필요하면 `app/main.py` 의 `allow_origins` 를 조정한다.

---

## 2. 디렉터리 구조

```
backend/
├── app/
│   ├── engine.py     # 프레임 포맷 · CRC16 · 값 인코딩/디코딩 · 시뮬레이터
│   ├── db.py         # SQLite 스키마(5테이블) + 시드 데이터
│   ├── main.py       # 앱 수명주기 · 캐시 · 패킷 처리 파이프라인 · WS 브로드캐스트
│   └── routes.py     # REST 엔드포인트 + WebSocket 라우트
├── scripts/
│   ├── smoke_test.sh       # curl 기반 REST 왕복 검증 (38개 항목)
│   ├── verify_runtime.sh   # 시뮬레이터 토글 · DB 초기화 동작 검증 (9개 항목)
│   ├── ws_check.py         # WebSocket 스냅샷 수신·필드 검증
│   ├── relation_check.py   # 관계 활성 + 대상 기기 반응 검증
│   └── relation_verify.py  # 관계 히스테리시스(플리커) 검증 — 시드 관계 4개 발동 + 1초 미만 활성 구간 0개 확인
├── tests/
│   ├── test_engine.py      # 엔진 단위 테스트 (프레임/CRC/타입)
│   └── test_api.py         # API 통합 테스트 (FastAPI TestClient)
├── data/                # fieldmon.db (gitignore 대상)
├── requirements.txt     # 런타임 의존성
├── requirements-dev.txt # 개발/테스트 의존성 (+ httpx)
└── README.md
```

---

## 3. 아키텍처

```
시뮬레이터 / 실기기(RS-485·232·EtherCAT)
        │  바이트 프레임
        ▼
   engine.parse_frame()        ← STX·길이·CRC16 검증, 형식이 깨졌으면 None
        │
        ▼
   main.process_frame()        ← 디바이스 매핑 → 포인트 디코딩 → 알람 판정
        │          │                    │
        │          │                    └── relations 평가 (활성 링크 계산)
        │          ▼
        │   telemetry_logs 적재 (SQLite)
        ▼
   STATE (캐시: devices / points / relations / latest / packets)
        │
        ├──► REST  (/api/**)
        └──► WS    (/ws/telemetry, 300ms 주기 스냅샷 브로드캐스트)
```

**모듈 역할**

- `engine.py` — 프로토콜 계층. 프레임 조립/분해, CRC16- Modbus, 데이터 타입 인코딩/디코딩,
  값 비교(`compare`), 시뮬레이터(웨이브 기반 가상 측정값).
- `db.py` — 스키마 정의와 시드. 5개 테이블.
- `main.py` — 상태 보관소(`STATE`)와 처리 파이프라인. 패킷 1개가
  `파싱 → 포인트 값 계산 → 알람 판정 → 관계 평가 → 로그 적재 → WS 반영` 흐름으로 처리된다.
- `routes.py` — HTTP/WS 엔드포인트. 입력 검증과 오류 코드(400/404/409) 처리를 담당한다.

**실기기 확장 지점** — `engine.Simulator`가 프레임 공급자다.
실기기를 붙일 때는 동일 인터페이스(프레임을 만들어 `process_frame()`에 넘기는 것)로
직렬 수신 루프를 구현해 대체하면, 이후 파싱·알람·관계·저장·WS 경로는 그대로 재사용된다.

---

## 4. 프레임 포맷

```
7E | addr(1) | 03 | len(1) | data[N] | CRC16-LE(2) | 7E
```

| 필드 | 설명 |
|---|---|
| `7E` | 프레임 시작/끝 (STX/ETX, 양끝 동일) |
| `addr` | 슬레이브 주소 (1~247) |
| `03` | 기능 코드 (Read Holding Registers) |
| `len` | 데이터 길이(바이트) |
| `data` | 레지스터 페이로드 |
| `CRC16` | Modbus CRC16, **리틀 엔디안**으로 appended |

CRC 계산 대상은 `addr | 03 | len | data` (CRC 필드 제외) 이며 초기값 `0xFFFF`,
다항식 `0xA001` 이다.

```python
# 예: slave 1, payload 64 00 (리틀엔디언: 0x0064 = 100)
# 프레임 = 7E 01 03 02 64 00 92 84 7E
```

**지원 데이터 타입** (`engine.DATA_TYPE_BYTES`)

| 타입 | 바이트 | 설명 |
|---|---|---|
| `INT8` / `UINT8` | 1 | 8비트 정수 |
| `BIT` | 1 | 0/1 플래그 |
| `INT16` / `UINT16` | 2 | 16비트 정수 |
| `INT32` / `UINT32` | 4 | 32비트 정수 |
| `FLOAT32` | 4 | IEEE 754 단정밀도 |

값 변환: 실측값 = 디코딩값 × `scale`. 인코딩은 그 역연산(`value / scale`) 후 타입 범위로 클램프한다.
`scale` 이 0 이거나 음수여도 그대로 동작한다 (예: 진공도 `scale = -0.1`).

**포인트 정의 검증** — `data_type` 은 지원 타입만 저장할 수 있고, `byte_length` 는
해당 타입의 자연 길이와 일치해야 한다. 잘못된 타입은 API 단계에서 400 으로 거절된다.
(미지원 타입이 DB 에 들어가면 해당 기기의 프레임 조립이 깨져 그 기기 한 대가 침묵하므로,
API 계층에서 차단하는 것이 필수다.)

---

## 5. 데이터베이스 스키마 (SQLite)

| 테이블 | 설명 | 주요 컬럼 |
|---|---|---|
| `serial_configs` | 시리얼/시뮬레이터 설정 (1행 고정) | `port`, `baudrate`, `data_bits`, `parity`, `stop_bits`, `frame_timeout_ms`, `simulator` |
| `devices` | 등록 기기 | `slave_address`(unique 1~247), `name`, `description`, `pos_x/y/z`, `mesh_id` |
| `data_points` | 기기별 레지스터/바이트 매핑 | `device_id`→devices, `name`, `byte_index`, `byte_length`, `data_type`, `scale`, `unit`, `alarm_min`, `alarm_max` |
| `data_relations` | 포인트 간 조건 관계 (링크) | `source_point_id`, `target_point_id`, `condition_op`, `threshold`, `description`, `color` |
| `telemetry_logs` | 수신 패킷 원본 + 파싱 결과 | `ts`, `device_id`, `raw_hex`, `parsed`(JSON) |

- `parsed` 컬럼은 `[{point_id, name, value, unit, alarm, min, max, device}]` 배열의 JSON 이다.
- `telemetry_logs` 는 1000건이 넘으면 최근 1000건만 남도록 자동 정리된다.
- `alarm_min` / `alarm_max` 는 선택 값이며 `PUT /api/datapoints/{id}` 에 `null` 을 주면 해제된다.

---

## 6. 시뮬레이터

- **10대 공장 설비**: 사출성형 펌프 A, 냉각팬 1호기, 공기 컴프레서 A, 컨베이어 드라이브,
  보일러 본체, 공조기 HVAC-1, 자가용 발전기, 진공 포장기, 칠러 CH-1, 메인 배전반.
- 각 포인트 값은 사인파 + 가우시안 노이즈(`engine.WAVE_TABLE`)로 생성된다.
- **과열 스파이크**: 펌프 베어링 온도는 45초 주기로 12초간 88°C 이상을 유지한다.
  컴프레서 토출 압력도 간헐적으로 경계(9.3bar)를 넘는다.
- **관계 반응**: 관계 조건이 성립하면 대상 기기의 값이 가동된다
  (예: 펌프 과열 → 냉각팬 RPM 상승, 보일러 과열 → 펌프 가압, 배전반 과부하 → 발전기 출력).
  배율은 `main.RELATION_BOOST`(1.35)이며 알람 상한을 넘지 않도록 제한된다.
- **송출 방식**: 등록된 기기를 라운드로빈으로 0.45초에 1대씩.
  기기 10대 기준 동일 기기의 재보고 주기는 4.5초다.
- DB 에 포인트가 하나도 없는 기기는 라운드로빈에서 제외된다.
- 시뮬레이터는 **실제 프레임 바이트를 만들고 실제 파서 경로를 탄다.**
  즉 시뮬레이터 값이 로그·알람·관계·WS 에 흐르는 경로가 실기기와 동일하다.

---

## 7. REST API 요약

모든 응답은 JSON. 오류는 `{"detail": "..."}` 형태의 4xx 로 반환한다.

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/health` | 헬스체크 (`ok`, `uptime_s`) |
| GET | `/api/stats` | 통계 (`total_packets`, `devices_online`, `devices_total`, `relations_active`, `simulator`, `alarms`, `telemetry_logs`, `last_packet_ts`) |
| GET | `/api/serial/config` | 시리얼 설정 조회 |
| PUT | `/api/serial/config` | 시리얼 설정 저장 (`port`/`baudrate`/`data_bits`/`parity`/`stop_bits`/`frame_timeout_ms`/`simulator`) |
| GET | `/api/serial/ports` | OS의 시리얼 포트 목록 |
| POST | `/api/serial/simulator` | 시뮬레이터 토글 `{"enabled": true\|false}` |
| GET | `/api/devices` | 기기 목록 |
| POST | `/api/devices` | 기기 등록 (`slave_address` 필수, 1~247) |
| PUT | `/api/devices/{id}` | 기기 수정 |
| DELETE | `/api/devices/{id}` | 기기 삭제 (포인트·관계 연쇄 삭제) |
| GET | `/api/datapoints?device_id=` | 포인트 목록 (기기 필터 가능) |
| POST | `/api/datapoints` | 포인트 등록 (`data_type`·`byte_length` 검증) |
| PUT | `/api/datapoints/{id}` | 포인트 수정 (`alarm_min`/`alarm_max` 는 `null` 으로 해제 가능) |
| DELETE | `/api/datapoints/{id}` | 포인트 삭제 |
| GET | `/api/relations` | 관계 목록 |
| POST | `/api/relations` | 관계 등록 (`condition_op` ∈ `> < >= <= == !=`) |
| PUT | `/api/relations/{id}` | 관계 수정 |
| DELETE | `/api/relations/{id}` | 관계 삭제 |
| GET | `/api/logs?limit=&device_id=` | 텔레메트리 로그 (최대 500건) |
| GET | `/api/db/backup` | DB 백업 파일 다운로드 (`Content-Disposition` 첨부, 서버 임시 파일은 전송 후 삭제) |
| POST | `/api/db/backup` | DB 백업 파일 다운로드 (POST도 지원) |
| POST | `/api/db/reset` | 시드 데이터로 초기화 (로그·카운터·AUTOINCREMENT 포함). GET 은 405 |
| POST | `/api/serial/inject` | 원시 프레임 수동 주입 `{"hex": "7E 01 03 02 64 00 92 84 7E"}` |
| WS | `/ws/telemetry` | 300ms 주기 스냅샷 브로드캐스트 |

**상태 코드 규칙**

| 코드 | 상황 |
|---|---|
| 400 | 필수값 누락 / 숫자가 아닌 값 / 값 범위 초과 / 미지원 `data_type`·`condition_op` / `byte_length` 불일치 / `byte_index + byte_length > 255` / `scale = 0` / `alarm_min > alarm_max` / hex·CRC 오류 |
| 404 | 존재하지 않는 기기·포인트·관계 (참조 대상 포함), 잘못된 프레임 |
| 409 | `slave_address` 중복 (생성·수정 모두), 태그·규칙 이름 중복 |

---

## 8. WebSocket 스냅샷

`ws://127.0.0.1:8710/ws/telemetry` 에 연결하면 **즉시 1건**을 보내고 이후 300ms마다 스냅샷을 보낸다.

```json
{
  "type": "snapshot",
  "ts": 1795181798.102,
  "devices": [{
    "id": 1, "slave_address": 1, "name": "사출성형 펌프 A",
    "description": "유압 펌프 본체, 1구역",
    "pos_x": 0.0, "pos_y": 0.0, "pos_z": 0.0, "mesh_id": "box",
    "online": true, "last_seen": 1795181798.05,
    "values": [{"point_id": 1, "name": "토출 압력", "value": 11.5,
                "unit": "bar", "alarm": null, "min": 1.0, "max": 25.0}],
    "alarms": 0
  }],
  "active_relations": [{
    "id": 1, "source_point_id": 2, "target_point_id": 4,
    "description": "펌프 과열 시 냉각팬 가동", "color": "#22d3ee",
    "source_device_id": 1, "target_device_id": 2
  }],
  "packets": [{"ts": 1795181797.9, "device": "공기 컴프레서 A", "slave": 3,
               "hex": "7E 03 03 04 59 00 BD 02 3B FE 7E",
               "summary": "토출 압력=8.9bar, 토출 온도=70.1°C"}],
  "total_packets": 18,
  "simulator": true,
  "uptime_s": 84.0
}
```

- `online` — 마지막 패킷 후 8초 이내면 true (기기 재보고 주기 4.5초 대비 여유).
- `active_relations` — 소스 포인트가 조건을 만족하고 그 값이 최신(8초 이내)일 때만 포함된다.
  시뮬레이터를 끄면 관계도 자동으로 꺼진다.
- 값에 `NaN`/`Infinity` 가 포함되지 않는다(프런트 `JSON.parse` 오류 방지).

---

## 9. 검증

```bash
cd backend && . .venv/bin/activate

# 9-1. 단위/통합 테스트 (48개)
python -m unittest discover -s tests -v

# 9-2. REST 왕복 검증 — 서버가 떠 있어야 한다 (38개 항목)
bash scripts/smoke_test.sh

# 9-3. 런타임 동작 검증 — 시뮬레이터 토글 / DB 초기화 (9개 항목)
bash scripts/verify_runtime.sh

# 9-4. WebSocket 스냅샷 수신 검증
python scripts/ws_check.py

# 9-5. 관계 활성 + 대상 기기 반응 검증
python scripts/relation_check.py

# 9-6. 관계 히스테리시스(플리커) 검증 — 시드 관계 4개 발동 + 1초 미만 활성 구간 0개 확인
python scripts/relation_verify.py
```

현재 확인된 상태: 테스트 48/48 통과, REST 38/38 통과, 런타임 9/9 통과.

---

## 10. 문제해결

| 증상 | 확인 사항 |
|---|---|
| `Address already in use` | `lsof -ti :8710` 로 기존 프로세스를 종료하고 다시 기동 |
| 프런트에서 API 호출 실패 (CORS) | Vite 프록시를 쓰거나 `app/main.py` 의 `allow_origins` 에 오리진 추가 |
| 시뮬레이터 데이터가 안 보임 | `GET /api/serial/config` 의 `simulator` 값과 `GET /api/stats` 의 `total_packets` 증가 여부 확인. `POST /api/serial/simulator {"enabled": true}` 로 강제 ON |
| 기기가 계속 오프라인 | 해당 기기에 `data_points` 가 있는지 확인 (포인트가 없으면 송출 대상이 아니다) |
| 기기 한 대만 값이 안 나옴 | 서버 로그의 `[simulator] ... 인코딩 실패(스킵)` 확인 → 해당 포인트의 `data_type`/`byte_length` 를 점검 |
| DB 를 초기화하고 싶다 | `POST /api/db/reset` — 시드 데이터로 되돌리고 AUTOINCREMENT 도 재설정한다 |
| 백업 파일이 안 보인다 | `backend/data/` 아래 `fieldmon-backup-<타임스탬프>.db` 로 생성된다 (gitignore 대상) |

---

## 11. 알려진 제약

- 단일 SQLite 커넥션을 공유한다. 대량 기기(수백 대)에서는 커넥션 풀과 배치 적재를 검토한다.
- 시뮬레이터는 Round-Robin 1:1 송출이므로 기기 수가 늘면 개별 기기의 갱신 주기가 길어진다.
- RS-485/EtherCAT 실기기 수집기는 아직 구현되지 않았다 (`engine.Simulator` 가 프레임 공급자 역할을 한다).
- `telemetry_logs` 는 최근 1000건만 유지한다(장기 보관 필요 시 별도 아카이브).
