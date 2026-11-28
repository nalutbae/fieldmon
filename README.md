# FieldMon — 산업용 필드버스 통합 모니터링 프레임워크

RS-485 / RS-232 / Ethernet 산업 필드버스를 **한 화면에 모으는 관제 콘솔**.
FastAPI + SQLite 백엔드, React + Vite 프론트엔드, WebSocket 실시간 스냅샷,
3D 디지털 트윈까지 포함한다.

**프로토콜 드라이버** — 자체 프레임(수동 수신) · **Modbus RTU**(시리얼 폴링) ·
**Modbus TCP**(네트워크 폴링)를 설정 하나로 전환한다. 포인트마다 바이트 순서
(ABCD/CDAB/BADC/DCBA)와 비트 위치를 지정할 수 있어 일반 PLC·계측기를 그대로 붙일 수 있다
([§4.7](#47-modbus-rtu--tcp-연결)).

**실제 RS-485 어댑터 없이도 바로 동작한다** — 10대 공장 설비를 모사하는 내장
시뮬레이터가 기본으로 켜져 있다.

| | |
|---|---|
| 백엔드 | FastAPI · aiosqlite · pyserial · WebSocket |
| 프론트엔드 | React 19 · TypeScript · Vite 8 · Tailwind v4 · Zustand · three.js |
| 저장소 | SQLite (`backend/data/fieldmon.db`) |
| 화면 | 7탭 관제 콘솔 — 라이브 모니터 / 기기 매퍼 / 관계 빌더 / 태그 / 알람 액션 / 3D 트윈 / 설정·DB |

> **사용설명서** — 설치·운영 담당자를 위한 설명서는 [`docs/`](docs/README.md) 에 있습니다.
> `docs/index.html` 을 브라우저로 열거나(오프라인 동작), 배포용 PDF
> [`docs/download/FieldMon_UserManual_KO_v1.0.pdf`](docs/download/FieldMon_UserManual_KO_v1.0.pdf) 를 쓰세요.

---

## 목차

1. [스크린샷](#1-스크린샷)
2. [기능 개요](#2-기능-개요)
3. [아키텍처](#3-아키텍처)
   - [3.1 백엔드](#31-백엔드) · [3.2 프론트엔드](#32-프론트엔드) · [3.3 DB](#33-db-스키마) · [3.4 프레임 포맷](#34-프레임-포맷) · [3.5 시뮬레이터](#35-시뮬레이터) · [3.6 I/O 드라이버](#36-io-드라이버-프로토콜)
4. [실행법](#4-실행법) — [4.7 Modbus RTU / TCP 연결](#47-modbus-rtu--tcp-연결)
5. [관측성 (Prometheus · Loki · Grafana)](#5-관측성-prometheus--loki--grafana)
6. [API 요약](#6-api-요약)
7. [검증 스크립트](#7-검증-스크립트)
8. [문제해결](#8-문제해결)
9. [디렉터리 구조](#9-디렉터리-구조)

---

## 1. 스크린샷

> 사용설명서용 스크린샷은 `docs/tools/capture.py` 로 자동 캡처합니다 (UI 가 바뀌면 다시 실행).

| 탭 | 캡처 파일 |
|---|---|
| Live Monitor | [`docs/assets/img/monitor.png`](docs/assets/img/monitor.png) |
| Devices & Data Mapper | [`docs/assets/img/devices.png`](docs/assets/img/devices.png) |
| Relations Builder | [`docs/assets/img/relations.png`](docs/assets/img/relations.png) |
| Tags | [`docs/assets/img/tags.png`](docs/assets/img/tags.png) |
| 알람 액션 | [`docs/assets/img/alarms.png`](docs/assets/img/alarms.png) |
| 3D Digital Twin | [`docs/assets/img/twin.png`](docs/assets/img/twin.png) |
| Settings & DB | [`docs/assets/img/settings.png`](docs/assets/img/settings.png) |

---

## 2. 기능 개요

### Tab 1 — Live Monitor (라이브 모니터)

- 10대 설비 카드 그리드 — 온라인 LED, 슬레이브 주소, 포인트별 실측값 + 미니 게이지 + 단위
- 경보 발생 시 값이 빨갛게 강조되고, 상단 상태 바의 알람 카운터가 증가
- **Raw Hex 콘솔** — 수신 프레임을 `타임스탬프 · 슬레이브 주소 · HEX · 파싱 요약` 으로 표시
  - 일시정지 / 텍스트 필터 / 클리어 지원
  - 패킷은 최대 300줄까지 누적 (중복 제거 키 `ts|slave|hex`)
- 상단 상태 바 — WS 연결 상태 · 초당 패킷 수(pps) · 온라인/전체 · 알람 · 시뮬레이터 토글

### Tab 2 — Device & Data Mapper (기기·데이터 정의)

- 기기 CRUD — 슬레이브 주소(1~247), 3D 좌표(`pos_x/y/z`), `mesh_id`
- 데이터 포인트 CRUD — 이름, `byte_index`, `byte_length`, `data_type`, `scale`, 단위, 경보 하한/상한
  - `byte_length` 는 `data_type` 의 자연 길이와 **반드시 일치**해야 합니다 (서버 400)
  - 경계 해제는 `alarm_min` / `alarm_max` 를 `null` 로 보내면 됩니다
- **바이트 테스터** — 최근 수신 프레임을 헤더 / 페이로드 / CRC 로 시각화
  - 페이로드 바이트를 클릭하면 그 오프셋으로 포인트 정의를 바로 만들 수 있습니다

### Tab 3 — Data Correlation & Flow Builder (관계 빌더)

- 데이터 상관관계 CRUD — 소스 포인트, 조건(`> < >= <= == !=`), 임계값, HEX 색상
- 조건 요약 문자열을 한 곳(`lib/relations.ts`)에서 생성 — 목록 카드와 폼 미리보기가 같은 포맷
  - 예: `사출성형 펌프 A · 베어링 온도 >= 77.25 → 냉각팬 1호기 · 팬 RPM`
- 활성 관계는 백엔드가 계산해 WS 스냅샷으로 내려줍니다 (프런트에서 재계산하지 않음)

### Tab 4 — 3D Digital Twin (3D 디지털 트윈)

- three.js 기반 3D 설비 배치도 — 그리드, 조명, 그림자, OrbitControls
- 기기 박스 색상 = 상태 (정상 `#34d399` / 경계 `#f59e0b` / 알람 `#ef4444`)
- 활성 관계는 광휘 튜브 + 흐르는 파티클로 표시
- 기기 클릭 → 우측 패널에 포인트 상세 (알람 · 선택 · 호버 기기만 라벨 표시)
- Bloom / 자동회전 / 시점 리셋 버튼, FPS HUD
- three.js 번들은 `React.lazy` 로 분리 — Tab 4 를 처음 열 때만 로드됩니다

### Tab 5 — Communication & DB Settings (통신 설정·DB 관리)

- **시리얼 설정 폼** — 포트명(OS 포트 조회 버튼 포함), baudrate(9600~115200), data bits(7/8),
  parity(N/E/O), stop bits(1/2), 프레임 타임아웃(ms) → `PUT /api/serial/config`
  - 저장하면 DB `serial_configs` 행에 반영되고 백엔드 로그에 남습니다
- **시뮬레이터 토글** — `POST /api/serial/simulator`
  - "끄면 실기기가 있어야 동작합니다" 안내 문구 + 현재 설정 포트 표시
- **DB 관리**
  - 통계 — `telemetry_logs` 건수, 마지막 패킷 시각, 총 패킷, 온라인 기기 (실시간 갱신)
  - 백업 — `GET /api/db/backup` → 브라우저 다운로드 (SQLite 백업 API로 일관된 스냅샷 생성)
  - **기본 공장 데이터로 리셋** — 확인 다이얼로그를 거친 뒤 `factory` 데이터셋으로
    되돌립니다 (AUTOINCREMENT 카운터까지 되돌려 재현 가능한 상태로 만듭니다)
    - 라벨을 "기본 공장 데이터로 리셋" 으로 명시한 이유: 데이터셋 *전환* 과
      *리셋* 은 개념이 다릅니다. 전환은 아래 **데이터셋 프로파일** 패널이 담당하고,
      이 버튼은 항상 `factory` 로 되돌리는 전용입니다.
- **데이터셋 프로파일** (Tab 5 하단, 전체 너비)
  - `GET /api/datasets` 로 프로파일 목록을 카드형으로 표시 (이름·설명·기기/포인트/관계 건수)
  - 현재 활성 프로파일은 "현재 사용 중" 배지 + 전환 버튼 비활성화
  - 전환은 파괴적 — 확인 다이얼로그("현재 데이터(텔레메트리 로그 포함)가 모두 삭제됩니다.
    계속할까요?")를 반드시 거쳐야 실행됩니다
  - `blank` 는 "완전 초기화 — 운영 시작용" 붉은 경고 스타일로 구분 (기기 0대)
  - 전환 성공 시 전역 토스트 + 서버 메모리 상태·프런트 캐시(기기 목록·통계) 모두 재조회

---

## 3. 아키텍처

```
┌──────────────────────────── 브라우저 ────────────────────────────┐
│  React 19 + Zustand + Tailwind v4 (5탭 단일 페이지)               │
│                                                                   │
│  Tab1 Live    Tab2 Mapper    Tab3 Relations   Tab4 3D     Tab5    │
│  Monitor      CRUD/Byte     조건 빌더        Twin      Settings   │
│      │            │             │              │          │        │
│      └────────────┴──────┬──────┴──────────────┴──────────┘        │
│                           │                                       │
│                 REST /api/*  (fetch)      WebSocket /ws/telemetry  │
└───────────────────────────┼───────────────────────────────────────┘
                            │  Vite dev proxy (5173 → 8710)
┌───────────────────────────┼───────────────────────────────────────┐
│  FastAPI (uvicorn, 127.0.0.1:8710)                                │
│  ├─ routes.py    REST 엔드포인트                                  │
│  ├─ main.py      수신 파이프라인 · WS 브로드캐스트(0.3s) · 수명주기│
│  ├─ engine.py    프레임 파서 · CRC16 · 값 인코딩/디코딩            │
│  │               관계 평가(히스테리시스 포함)                        │
│  ├─ db.py        SQLite 스키마 + 시드 데이터                       │
│  └─ serial       pyserial 실수신 경로 (시뮬레이터 OFF 시)           │
└───────────────────────────┬───────────────────────────────────────┘
                            │
                    SQLite  backend/data/fieldmon.db
```

### 3.1 백엔드

| 파일 | 역할 |
|---|---|
| `backend/app/main.py` | 앱 수명주기, 기기/포인트 캐시, 패킷 처리 파이프라인, WS 브로드캐스트 |
| `backend/app/routes.py` | REST 엔드포인트 + WebSocket 라우트 |
| `backend/app/engine.py` | 프레임 포맷, CRC16(Modbus), 값 인코딩/디코딩(바이트 순서·비트), 관계 평가 |
| `backend/app/codec.py` | 데이터 타입 길이 · 바이트 순서(ABCD/CDAB/BADC/DCBA) 규칙 |
| `backend/app/drivers/` | I/O 드라이버 — Modbus 코덱 · RTU/TCP 폴링 마스터 · 가상 슬레이브 (§3.6) |
| `backend/app/serial_reader.py` | `fieldmon` 드라이버 — 자체 프레임 수동 수신 (길이 기반 조립) |
| `backend/app/db.py` | SQLite 스키마 + 마이그레이션 + 데이터셋 시드 |

**수신 파이프라인** — 드라이버가 프레임(또는 Modbus 응답)을 받음 → 검증(CRC 등) →
`process_payload()` 에서 포인트 디코딩 → 경보 판정 → `telemetry_logs` 기록 →
`evaluate_relations()` → WS 스냅샷 broadcast. 디코딩 이후 단계는 프로토콜과 무관하게 동일합니다.

**타이밍** — 시뮬레이터는 **0.45초**마다 패킷을 만들고, WS 스냅샷은 **0.3초**마다 방송합니다.
두 주기가 달라서 스냅샷 2회 차분만 보면 pps가 0 ↔ 3.3 으로 출렁입니다.
프런트는 4초 롤링 윈도우 평균으로 pps를 계산해 이 요동을 없앴습니다.

**관계 히스테리시스** — `evaluate_relations()` 는 이미 활성인 관계에 대해
임계값 − 마진(`RELATION_MARGIN_RATIO=0.03` / `RELATION_MARGIN_MIN=0.5`) 안에서
유지하고, 비활성 관계는 기존 엄격 임계값으로만 활성화합니다(Smith trigger).
임계값 근처에서 링크가 매 스냅샷마다 깜빡이는 문제를 막습니다.

### 3.2 프론트엔드

| 파일 | 역할 |
|---|---|
| `src/store.ts` | 전역 Zustand 스토어 + WS 소켓 수명주기 + REST 클라이언트 |
| `src/settingsStore.ts` | Tab 5 전용 스토어 (설정 · 통계 · 포트) |
| `src/mapperStore.ts` | Tab 2/3 공통 스토어 (기기·포인트·관계 목록) |
| `src/types.ts` | 백엔드 응답 모델 (snake_case 유지 — 탭 간 매핑 규칙) |
| `src/lib/` | 바이트 해석(`bytes.ts`), 관계 요약(`relations.ts`), 포맷 유틸 |
| `src/components/` | UI 컴포넌트 (탭별 폴더로 분리) |

- 라우팅은 `react-router` 없이 Zustand `activeTab` 상태 기반 (스택 고정)
- `three.js` 는 `React.lazy` 로 코드 스플리팅 — 초기 번들에서 제외
- WS 재연결은 지수 백오프(1초 → 1.8배 → 최대 15초) + 지터 — 탭 다수 동시 재연결 시 백엔드 쏠림 방지

### 3.3 DB 스키마

5개 테이블. `ON DELETE CASCADE` 로 참조 정합을 보장합니다.

| 테이블 | 내용 | 삭제 규칙 |
|---|---|---|
| `serial_configs` | 통신 설정 (id=1 단일 행) | 초기화 시 유지 |
| `devices` | 기기 (슬레이브 주소 1~247 UNIQUE, 3D 좌표) | 포인트·관계 cascade |
| `data_points` | 데이터 포인트 (byte_index/length/type/scale/경계) | 기기 삭제 시 cascade |
| `data_relations` | 상관관계 (조건·임계값·색상) | 포인트 삭제 시 cascade |
| `telemetry_logs` | 수신 로그 (원시 HEX + 해석 JSON) | 기기 삭제 시 `SET NULL` |

> **주의**: 기기를 삭제하면 그 기기의 포인트와, 그 포인트를 참조하는 관계까지 함께 지워집니다.
> Tab 2 의 삭제 확인 다이얼로그가 이 사실을 사용자에게 고지합니다.

DB 는 **WAL 모드**(`synchronous=NORMAL`)로 엽니다. 프레임마다 커밋하는 쓰기 부하에서
fsync 를 줄이고, 백업 같은 읽기가 쓰기를 막지 않게 하기 위함입니다. 데이터 디렉터리에
`fieldmon.db-wal` / `fieldmon.db-shm` 파일이 함께 생기는 것은 정상입니다.

**태그 값 품질(quality)** — `good` · `unbound`(바인딩 대상 포인트 없음) · `bad`(계산 불가) ·
`stale`(소스 기기가 온라인 타임아웃 8초 동안 침묵 — 마지막 값을 표시 중).
파생(수식) 태그는 입력 중 하나라도 `stale` 이면 `stale` 이 되고, 기기가 다시 보고하면
자동으로 `good` 으로 돌아옵니다.

### 3.4 프레임 포맷

```
 0x7E │ addr │ 0x03 │ len │  payload[len]   │  CRC16 (LE, Modbus)  │ 0x7E
  STX  │ 1B   │ func │ 1B  │  데이터 영역   │        2B            │  STX
```

- `7E` — 프레임 시작/끝 바이트
- `addr` — RS-485 슬레이브 주소 (1~247)
- `0x03` — 기능 코드 (Read Holding Registers)
- `len` — 페이로드 바이트 수
- `payload` — 데이터 영역 (`byte_index` 는 **이 영역 기준** 오프셋 — 헤더·CRC 제외)
- `CRC16` — Modbus CRC, 리틀 엔디언. `addr|func|len|payload` 에 대해 계산

**지원 데이터 타입과 자연 바이트 길이**

| 타입 | 길이 | 타입 | 길이 |
|---|---|---|---|
| `INT8` / `UINT8` / `BIT` | 1 | `INT32` / `UINT32` / `FLOAT32` | 4 |
| `INT16` / `UINT16` | 2 | | |

`byte_length` 가 이 값과 다르면 백엔드는 **400** 으로 거절합니다 (생성·수정 모두 —
수정 시 `data_type` 만 바꾸면 길이는 자동으로 맞춰집니다).
프런트도 `types.ts` 의 `DATA_TYPE_BYTES` 로 같은 규칙을 1차 검증합니다.

**포인트 정의 규칙** (위반 시 400) — `len` 필드가 1바이트이므로
`byte_index + byte_length ≤ 255`, `scale ≠ 0`, `alarm_min ≤ alarm_max`.
기기 `slave_address` 중복은 409, 존재하지 않는 기기·포인트 참조는 404 입니다.

**CRC 불일치 프레임은 버려집니다** — 형식이 깨진 프레임 하나가 수신 스트림 전체를
막지 않도록, 파싱 실패는 예외가 아니라 `None` 을 반환합니다.

**0x7E 는 데이터 안에도 나올 수 있습니다** — 이 포맷에는 바이트 스터핑이 없어서
값 126, 슬레이브 주소 126, CRC 바이트 등에 `0x7E` 가 그대로 실립니다. 따라서 실기기 수신기는
"다음 0x7E 까지" 가 아니라 **`len` 필드로 프레임 길이를 계산**하고, 끝 바이트(`0x7E`)와
CRC 가 맞을 때만 프레임으로 확정합니다. 검증에 실패하면 시작 바이트 1개만 버리고
재동기화하므로 뒤따르는 정상 프레임을 잃지 않습니다.

**바이트 순서 (포인트별 `byte_order`)** — 32비트 값의 바이트를 최상위부터 A B C D 라 할 때 와이어에 실리는 순서.

| 값 | 의미 | 주 사용처 |
|---|---|---|
| `ABCD` | 빅 엔디언 | **Modbus 표준** (레지스터 = 빅 엔디언, 상위 워드 먼저) |
| `CDAB` | 워드 스왑 | 하위 워드를 먼저 보내는 PLC 의 FLOAT32/INT32 |
| `BADC` | 바이트 스왑 | 워드 안 바이트만 뒤집힌 장비 |
| `DCBA` | 리틀 엔디언 | FieldMon 자체 프레임 기본값 — **기존 데이터는 모두 DCBA 로 마이그레이션되어 동작이 바뀌지 않습니다** |

16비트 값은 워드 안 순서만 의미가 있습니다(ABCD·CDAB → 빅, DCBA·BADC → 리틀). 1바이트 타입은 영향이 없습니다.

**비트 추출 (`bit_index`)** — 정수 타입(BIT/INT8/UINT8/INT16/UINT16/INT32/UINT32)에 지정하면 디코딩한 정수의
해당 비트(0 = LSB)만 0/1 로 읽습니다. 상태 워드의 비트별 포인트를 여러 개 만들 수 있고(같은 바이트 공유 허용),
Modbus 코일 n 은 `byte_index = n ÷ 8`, `bit_index = n mod 8` 인 `BIT` 포인트로 읽습니다.

### 3.5 시뮬레이터

- 10대 공장 설비(사출성형 펌프 A, 냉각팬 1호기, 공기 컴프레서 A, 컨베이어 드라이브,
  보일러 본체, 공조기 HVAC-1, 자가용 발전기, 진공 포장기, 칠러 CH-1, 메인 배전반)의
  응답 프레임을 주기적으로 생성
- 각 포인트는 사인/삼각 파형 + 노이즈 조합으로 값을 만들어냅니다
- 일부 시나리오(드럼 온도 스파이크, 메인 전류 급증 등)는 `_SPIKE_SCENARIOS` 로
  주기적으로 튀도록 만들어 **시드 관계 4개가 모두 실제로 발동**하게 합니다
- 시뮬레이터가 ON이면 `serial_configs.simulator = 1` 로 DB에 저장되어
  서버 재시작 후에도 같은 모드로 복귀합니다

**실기기 연결 (구현됨)** — 시뮬레이터를 끄면(`POST /api/serial/simulator {"enabled": false}` 또는 Tab 5 토글) 백엔드가
설정된 포트를 pyserial로 열어 실제 바이트를 수신합니다. 수신 경로는 시뮬레이터와 완전히 동일한
파서(`process_frame`)를 타므로, CRC 검증 → 알람 → 관계 평가 → WS 브로드캐스트까지 전부 동일하게 동작합니다.

- 프레이밍: `len` 필드 기반 조립 + 끝 바이트·CRC16-Modbus 검증 (§3.4), 불량 프레임은 버리고 계속 수신
- `frame_timeout_ms` (기본 50ms) 동안 새 바이트가 없는데 미완성 프레임이 남아 있으면
  버리고 재동기화합니다 (전송 중 끊김·노이즈 대응)
- 포트를 못 열거나 읽기 오류가 나면 지수 백오프(1→1.7→…→5초)로 자동 재연결하며,
  상태는 `GET /api/serial/status` (`connected`/`error`/`last_error`/`frames_rx`/`frames_bad`/
  `bytes_dropped`)와 WS 스냅샷의 `serial` 객체로 확인할 수 있습니다.
  `bytes_dropped` 는 재동기화로 버린 바이트 수 — 꾸준히 늘면 배선·종단저항·보드레이트를 점검하세요
- `FIELDMON_SERIAL_PORT` 환경변수를 지정하면 DB의 포트를 덮어씁니다 (Docker 패스스루용)

### 3.6 I/O 드라이버 (프로토콜)

`serial_configs.protocol` 로 실수신 드라이버를 고릅니다 (Tab 5 → Communication).

| protocol | 드라이버 | 전송 | 동작 |
|---|---|---|---|
| `fieldmon` (기본) | `SerialReader` | 시리얼 | 기기가 스스로 보내는 `7E…7E` 프레임을 **듣기만** 한다 |
| `modbus_rtu` | `ModbusRtuMaster` | 시리얼 | 기기마다 읽기 요청을 보내고 응답을 받는 **폴링 마스터** |
| `modbus_tcp` | `ModbusTcpMaster` | TCP | `tcp_host:tcp_port` 로 폴링 (unit id = 슬레이브 주소, 게이트웨이 1대 뒤 다수 기기 구성) |

- 폴링 마스터는 **기기별 폴링 설정**(`mb_function` 01/02/03/04 · `mb_start` 시작 주소 · `mb_count` 개수)대로
  매 주기(`poll_interval_ms`) 한 바퀴 읽습니다. `mb_count` 를 비우면 포인트 정의가 차지하는 범위로 자동 계산합니다.
- 응답의 **데이터 영역이 곧 페이로드**이므로 포인트의 `byte_index` 는 폴링 시작 주소 기준 오프셋입니다
  (레지스터 r → `(r − mb_start) × 2`).
- 기기 한 대의 무응답(`response_timeout_ms`)·예외 응답은 그 기기만 실패로 집계하고 다음 기기로 넘어갑니다.
  연결이 끊기면 지수 백오프로 재연결합니다. TCP 에서 이전 요청의 늦은 응답(다른 트랜잭션 ID)은 버립니다.
- RTU 는 요청 사이에 t3.5(19200bps 초과는 1.75ms) 무신호 구간을 둡니다.
- 폴링 중에는 온라인 판정 유예를 `max(8초, 폴링 주기 × 3)` 으로 늘립니다 (긴 주기에서 오프라인 깜빡임 방지).
- 상태(`GET /api/serial/status`, WS `serial`): `protocol` · `status` · `polls_ok` · `polls_failed` · `timeouts` ·
  `exceptions` · `cycle_ms` · `device_errors`(기기별 마지막 오류). 실패 사유는 Prometheus
  `fieldmon_packet_errors_total{reason="timeout|modbus_exception|bad_response|connect_error"}` 로도 집계됩니다.
- 새 프로토콜은 `app/drivers/base.py` 의 인터페이스(`start/stop/as_dict`)를 구현해 `app/drivers/__init__.py` 의
  `DRIVERS` 에 등록하면 됩니다. 디코딩 이후 파이프라인은 그대로 재사용됩니다.

---

## 4. 실행법

### 4.1 사전 준비

- Python **3.13** 이상
- Node.js **20** 이상 (22 LTS 권장)

### 4.2 백엔드

```bash
cd backend

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 개발 서버 (127.0.0.1:8710)
uvicorn app.main:app --host 127.0.0.1 --port 8710
```

기동하면 자동으로 `backend/data/fieldmon.db` 에 스키마를 만들고
시드 데이터(기기 10대 · 포인트 22개 · 관계 4개)를 넣습니다.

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
| 테스트 포함 설치 | `pip install -r requirements-dev.txt` |

### 4.3 프론트엔드 (개발)

```bash
cd frontend
npm install
npm run dev
```

→ **http://localhost:5173** 을 엽니다.

> ⚠️ **`localhost` 로 접속하세요.** Vite 8 은 기본적으로 `[::1]:5173` (IPv6)에 바인딩합니다.
> `127.0.0.1:5173` 은 다른 앱이 점유하고 있을 수 있어 접속이 되지 않습니다.

Vite dev 서버가 `/api` 와 `/ws` 를 `127.0.0.1:8710` 으로 프록시하므로
브라우저는 dev 오리진에만 접속합니다 — CORS · mixed-content 이슈가 없습니다.

### 4.4 프로덕션 빌드 서빙

```bash
cd frontend
npm run build        # tsc -b && vite build  →  frontend/dist/
```

`dist/` 는 정적 파일이므로 아무 정적 서버에나 올릴 수 있습니다.
`vite preview` 는 dev 와 동일한 프록시를 붙여서 로컬에서 확인용으로 쓸 수 있습니다.

```bash
npm run preview      # http://localhost:4173  (프록시 포함)
```

**단일 포트로 같이 배포하기** — 백엔드와 프런트를 같은 오리진에 두고
reverse proxy(nginx 등)로 `/api` 와 `/ws` 를 FastAPI 로 넘깁니다.
프런트의 `VITE_WS_URL` 환경변수로 WebSocket 주소를 덮어쓸 수도 있습니다.

```bash
# 예: 프런트 빌드 시 WS 주소 지정
VITE_WS_URL=wss://fieldmon.example.com/ws/telemetry npm run build
```

| 명령 | 용도 |
|---|---|
| `npm run dev` | Vite 개발 서버 (HMR) |
| `npm run build` | 타입 체크 + 프로덕션 빌드 |
| `npm run preview` | 빌드 결과 미리보기 (프록시 포함) |
| `npm run lint` | oxlint 정적 분석 |
| `npm run smoke:ws` | 브라우저 없이 WebSocket 스냅샷 스모크 테스트 |

---

### 4.5 Docker로 한 번에 실행

로컬 Python/Node 없이 Docker만 있으면 됩니다. 프런트는 정적 빌드 후 nginx가 서빙하고,
`/api`·`/ws`는 같은 오리진의 백엔드로 프록시됩니다. SQLite DB는 `fieldmon-data` 볼륨에 보존됩니다.

```bash
docker compose up --build      # 첫 실행 (빌드 포함)
# → http://localhost:8080      대시보드
docker compose down            # 종료 (데이터 유지)
docker compose down -v         # 종료 + DB 초기화
docker compose up --build -d   # 백그라운드 실행
```

- 백엔드는 호스트에 포트를 노출하지 않습니다 (8080 단일 포트).
- 접속 확인: `curl http://localhost:8080/api/health`
- 시드 데이터(기기 10대)는 첫 실행 시 자동 생성됩니다.

**RS-485 실기기 연결 (Linux 호스트)** — `docker-compose.hardware.yml` 오버레이를 사용합니다:

```bash
ls /dev/ttyUSB*                       # 컨버터 포트 확인 (보통 /dev/ttyUSB0)
sudo usermod -aG dialout $USER && newgrp dialout
export SERIAL_DEVICE=/dev/ttyUSB0
docker compose -f docker-compose.yml -f docker-compose.hardware.yml up --build
```

브라우저에서 **Settings → 시뮬레이터 OFF** 후 포트/보드레이트/패리티를 실기기에 맞게 저장하면
실수신이 시작됩니다. 상태는 `GET /api/serial/status` 로 확인합니다.

> **macOS(Docker Desktop)에서는 USB 시리얼을 컨테이너에 패스스루할 수 없습니다.**
> 이 경우 백엔드만 네이티브로 띄우고 프런트만 도커로 띄우거나(비권장 조합),
> 백엔드도 네이티브로 실행하세요:
>
> ```bash
> cd backend && source .venv/bin/activate
> uvicorn app.main:app --host 127.0.0.1 --port 8710
> ```
>
> 네이티브 실행도 시리얼 수신은 동일하게 동작합니다.

---

### 4.6 데이터셋 프로파일 (가상 DB 전환)

현장 데모·교육·실운영 전 리허설에 맞춰 **기기/포인트/관계 세트 전체를 통째로 갈아끼울 수 있다.**

| id | 이름 | 내용 |
|---|---|---|
| `factory` | 공장 설비 | 사출펌프·냉각팬·컴프레서·컨베이어·보일러·냉동기·발전기 등 10대 / 22포인트 / 관계 4건 (기본값) |
| `water` | 수처리장 | 원수펌프·침전지·여과지·응집제·염소주입·송수펌프·슬러지 등 10대 / 26포인트 / 관계 4건 |
| `building` | 스마트빌딩 | AHU·엘리베이터·냉동기·급수펌프·방재반·전력량계·FCU 등 10대 / 26포인트 / 관계 4건 |
| `blank` | 빈 데이터 | 완전 초기화 — 기기 0 / 포인트 0 / 관계 0 (실운영 시작 상태) |

전환은 DB를 **전체 삭제 후 재시드**하므로 텔레메트리 로그도 함께 지워진다. 확인 없이는 실행되지 않는다.

```bash
# 목록 조회
curl localhost:8080/api/datasets

# 전환 (confirm 필수, 텔레메트리 로그 포함 전체 삭제 후 재시드)
curl -X POST localhost:8080/api/db/load-dataset \
  -H 'Content-Type: application/json' \
  -d '{"name":"water","confirm":true}'
```

프론트에서는 **Tab 5 → 데이터셋 프로파일** 패널에서 전환할 수 있다.
카드형 목록 · 현재 사용 중 배지 · 파괴적 전환 확인 다이얼로그 · 성공 토스트를 갖춘다.
최초 부팅 시 기본 데이터셋은 `FIELDMON_SEED_DATASET` 환경변수로 바꿀 수 있다 (`factory` 기본).

> `POST /api/db/reset` 는 **현재 활성 데이터셋**을 따라간다 (water 로 전환한 뒤
> 호출하면 water 로 되돌린다). 프런트의 "기본 공장 데이터로 리셋" 버튼은 라벨과
> 동작을 일치시키기 위해 `POST /api/db/load-dataset {name:"factory"}` 를 쓴다.

> blank 로 전환하면 시뮬레이터는 아무 패킷도 방송하지 않는다. 실장비 연결 전
> DB만 깨끗하게 비우고 싶을 때 사용한다.

---

### 4.7 Modbus RTU / TCP 연결

**1) 기기 폴링 설정** — Tab 2 에서 기기마다 기능 코드 · 시작 주소(0 기반, 40001 → 0) · 개수(비우면 자동)를 지정합니다.

**2) 포인트 정의** — `byte_index` 는 시작 주소 기준(레지스터당 2바이트). Modbus 장비는 보통 바이트 순서 `ABCD`,
하위 워드를 먼저 보내는 장비의 32비트 값은 `CDAB`. 상태 워드의 비트는 `bit_index` 로 나눠 읽습니다.
바이트 테스터는 Modbus RTU/TCP 응답 프레임도 자동 판별해 보여줍니다.

**3) 프로토콜 전환** — Tab 5 → Communication 에서 Modbus RTU(포트·보드레이트·패리티) 또는 Modbus TCP(호스트·포트)를
고르고 저장한 뒤 시뮬레이터를 끕니다. 하단 "드라이버 상태" 에 폴링 통계와 기기별 오류가 실시간으로 표시됩니다.

```bash
curl -X PUT localhost:8710/api/serial/config -H 'Content-Type: application/json' \
     -d '{"protocol":"modbus_tcp","tcp_host":"192.168.0.10","tcp_port":502,"poll_interval_ms":1000}'
curl -X POST localhost:8710/api/serial/simulator -H 'Content-Type: application/json' -d '{"enabled":false}'
```

**하드웨어 없이 시험하기** — 가상 Modbus TCP 슬레이브가 FieldMon 의 현재 기기·포인트 정의를 읽어
(각 포인트의 바이트 순서·비트 그대로) 값을 응답합니다. 설정을 바꾸면 몇 초 안에 따라갑니다.

```bash
cd backend
python scripts/modbus_slave_sim.py --port 5020          # FieldMon API 기본값 http://127.0.0.1:8710
# 그다음 위 curl 로 tcp_host=127.0.0.1, tcp_port=5020 지정 + 시뮬레이터 OFF
```

> Docker 로 띄운 FieldMon 에서 호스트의 가상 슬레이브에 붙으려면 `tcp_host` 를 `host.docker.internal` 로 지정합니다.
> 실 Modbus TCP 장비(502)에는 Docker 에서도 그대로 연결됩니다 — USB 패스스루가 필요 없습니다.

---

## 5. 관측성 (Prometheus · Loki · Grafana)

docker compose 스택에 관측성 서비스 3종 + 대시보드가 내장되어 있다.

| 서비스 | 주소 | 용도 |
|---|---|---|
| Grafana | http://localhost:3000 | 대시보드 시각화 (기본 admin / admin, `GF_SECURITY_ADMIN_PASSWORD`로 변경 가능) |
| Prometheus | http://localhost:9090 | 백엔드 `/metrics` 5초 스크레이프 |
| Loki | http://localhost:3100 | 백엔드 프레임 로그 저장·검색 |
| Promtail | (내부) | 백엔드 컨테이너 stdout → Loki 전송 |

### 대시보드

Grafana 첫 실행 시 **FieldMon / FieldMon Overview** 대시보드가 프로비저닝되어 있다
(패킷/초, 알람 기기 수, 활성 관계, 시리얼 연결 상태, 프레임 로그 tail).

### 로그 검색 (Loki)

백엔드는 수신 프레임마다 JSON 한 줄을 `fieldmon.frame` 로거로 출력하고,
Promtail이 `job="fieldmon"` 라벨로 Loki에 적재한다. Grafana → Explore → Loki:

```logql
{job="fieldmon"} |= "베어링"                    # 특정 포인트/기기 검색
{job="fieldmon"} | json | device="사출성형 펌프 A"
{job="fieldmon"} | json | crc_ok="false"        # CRC 실패 프레임만
```

### 지표 (Prometheus)

- `fieldmon_packets_total{device,slave}` — 누적 수신 프레임
- `fieldmon_packet_errors_total{reason}` — parse_error / unknown_slave
- `fieldmon_alarms_active{device}`, `fieldmon_relations_active`
- `fieldmon_device_online{device}`, `fieldmon_simulator_enabled`, `fieldmon_serial_connected`

```promql
sum(rate(fieldmon_packets_total[1m])) by (device)
max(fieldmon_alarms_active)
```

### 프레임 로그 on/off / 샘플링

```bash
FIELDMON_LOG_FRAMES=0     # 프레임 로그 끄기 (기본 1)
FIELDMON_LOG_FRAME_SAMPLE=N  # N프레임당 1건만 로깅 (기본 1)
```

기본값은 `FIELDMON_LOG_FRAMES=1`, `FIELDMON_LOG_FRAME_SAMPLE=1` 이므로 **모든 프레임이 로깅**된다.
고속 버스에서 로그량이 부담되면 `FIELDMON_LOG_FRAME_SAMPLE=10` 처럼 N프레임당 1건만 남길 수 있다.

로그에는 기기 이름·슬레이브 주소·원시 바이트·해석값만 담긴다.
**계정·비밀키·토큰 같은 인증 정보는 절대 포함하지 않는다.** (모두 로컬 전용)

### macOS(Docker Desktop) 에서도 동작한다

관측성 스택은 Linux 전용 이미지가 아닌 **공용 이미지**(Prometheus / Loki / Promtail / Grafana)로
구성되어 있어 macOS Docker Desktop 에서 그대로 실행된다.

```bash
docker compose up --build
# → Grafana  http://localhost:3000  (admin / admin)
# → Prometheus http://localhost:9090
# → Loki      http://localhost:3100
```

- Promtail은 Docker 소켓(`/var/run/docker.sock`)으로 백엔드 컨테이너 로그를 직접 읽는다.
  Docker Desktop 은 도커 데몬을 Linux VM 안에서 돌리므로 **소켓 경로는 호스트와 컨테이너에서 동일**하다.
  (`/var/lib/docker` 마운트는 json-file 로그를 직접 읽기 위한 보조 경로다.)
- macOS 에서 **USB/RS-485 실기기**만 패스스루가 불가능하다(§4.5 참고).
  관측성 스택 자체는 시뮬레이터 모드로 정상 동작한다.

---

## 6. API 요약

모든 경로는 `/api` 접두사가 붙습니다. 요청·응답 필드는 **snake_case** 입니다.

### 시스템

| 메서드 | 경로 | 설명 |
|---|---|---|
| `GET` | `/api/health` | 헬스체크 · 업타임 |
| `GET` | `/api/stats` | 총 패킷 · 온라인 기기 · 활성 관계 · 경보 · 로그 건수 · 마지막 패킷 시각 |
| `GET` | `/api/logs?limit=&device_id=` | 수신 로그 (최신순) |
| `GET` | `/metrics` | **Prometheus 지표** (`text/plain; version=0.0.4`) — §5 참고 |
| `WS` | `/ws/telemetry` | 실시간 스냅샷 (0.3초 주기) |

### 시리얼 설정

| 메서드 | 경로 | 설명 |
|---|---|---|
| `GET` | `/api/serial/config` | 현재 통신 설정 (`protocol` · 시리얼 · `tcp_host/tcp_port` · `poll_interval_ms` · `response_timeout_ms`) |
| `PUT` | `/api/serial/config` | 설정 저장 (부분 갱신) — 저장 즉시 드라이버 재시작 |
| `GET` | `/api/serial/ports` | OS 시리얼 포트 목록 |
| `POST` | `/api/serial/simulator` | 시뮬레이터 ON/OFF — `{"enabled": true}` |
| `GET` | `/api/serial/status` | 드라이버 상태 (프로토콜/연결/프레임·폴링 통계/기기별 오류/마지막 오류) |
| `POST` | `/api/serial/inject` | 원시 패킷 수동 주입 (디버깅) |

### 기기 · 포인트 · 관계

| 메서드 | 경로 | 설명 |
|---|---|---|
| `GET` `POST` | `/api/devices` | 기기 목록 / 생성 (`mb_function` · `mb_start` · `mb_count`, 목록에는 자동 계산값 `mb_count_auto`) |
| `PUT` `DELETE` | `/api/devices/{id}` | 기기 수정 / 삭제 (포인트·관계 cascade) |
| `GET` `POST` | `/api/datapoints` | 포인트 목록(`?device_id=`) / 생성 (`byte_order` · `bit_index`) |
| `PUT` `DELETE` | `/api/datapoints/{id}` | 포인트 수정 / 삭제 (관계 cascade) |
| `GET` `POST` | `/api/relations` | 관계 목록 / 생성 |
| `PUT` `DELETE` | `/api/relations/{id}` | 관계 수정 / 삭제 |

### DB 관리

| 메서드 | 경로 | 설명 |
|---|---|---|
| `GET` `POST` | `/api/db/backup` | 일관된 SQLite 스냅샷 다운로드 (`FileResponse`, 전송 후 서버의 임시 파일 자동 삭제) |
| `POST` | `/api/db/reset` | 초기 시드로 복원 (로그·카운터·AUTOINCREMENT 초기화). **GET 은 405** — 링크 미리보기·프리페치로 초기화되는 것을 막는다 |

**주요 상태 코드** — `400` 잘못된 값(숫자가 아닌 값 · 타입/길이 불일치 · 범위 초과 ·
`alarm_min > alarm_max` 등), `404` 없는 리소스(참조 대상 기기·포인트 포함),
`409` 중복(슬레이브 주소 · 태그/규칙 이름 등). 입력 오류가 `500` 으로 새지 않도록 검증합니다.

<details>
<summary>응답 예시</summary>

```jsonc
// GET /api/stats
{
  "total_packets": 2598,
  "devices_online": 10,
  "devices_total": 10,
  "relations_active": 1,
  "simulator": true,
  "alarms": 0,
  "telemetry_logs": 1049,
  "last_packet_ts": "2026-11-21 00:22:02"
}

// GET /api/serial/config
{
  "id": 1,
  "port": "/dev/ttyUSB0",
  "baudrate": 115200,
  "data_bits": 8,
  "parity": "N",
  "stop_bits": 1,
  "frame_timeout_ms": 50,
  "simulator": 1,
  "updated_at": "2026-11-20 13:38:17"
}
```

</details>

---

## 7. 검증 스크립트

```bash
cd backend
source .venv/bin/activate

python -m unittest discover -s tests    # 단위·통합 테스트
bash scripts/smoke_test.sh              # REST 왕복
bash scripts/verify_runtime.sh          # 시뮬레이터 토글 · DB 초기화
python scripts/ws_check.py              # WS 스냅샷 필드 검증
python scripts/relation_check.py        # 관계 활성 + 대상 기기 반응
python scripts/relation_verify.py       # 관계 전환 간격(히스테리시스) 계측
```

관측성 스택 (docker compose up 후):

```bash
bash scripts/verify_observability.sh    # Prometheus 지표 · Grafana 대시보드 · Loki 프레임 로그 · 헬스체크
```

프론트엔드:

```bash
cd frontend
npm run lint      # oxlint — 0 warnings / 0 errors
npm run build     # tsc -b && vite build
npm run smoke:ws  # WS 스냅샷 수신 스모크 (백엔드 venv 필요)
```

---

## 8. 문제해결

### 백엔드가 기동되지 않는다 / 모듈을 못 찾는다

Hermes 같은 도구 환경에서는 `PYTHONPATH` 에 다른 site-packages 가 섞여
백엔드 venv 를 가리는 경우가 있습니다. `PYTHONPATH` 를 비우고 실행하세요.

```bash
cd backend
env -u PYTHONPATH .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8710
```

### 프론트엔드에 API 호출이 실패한다 (CORS / ECONNREFUSED)

1. **백엔드가 떠 있는지 확인** — `curl http://127.0.0.1:8710/api/health`
2. **Vite 프록시를 쓰고 있는지 확인** — 프런트는 `/api/...` 상대경로만 호출합니다.
   프록시가 빠져 있으면 `frontend/vite.config.ts` 의 `server.proxy` 를 확인하세요.
3. **직접 백엔드를 호출할 때만 CORS가 걸립니다** — 백엔드는
   `http://localhost:5173`, `http://127.0.0.1:5173` 만 허용합니다.
   다른 오리진이 필요하면 `backend/app/main.py` 의 `allow_origins` 에 추가하세요.

### 브라우저에 페이지가 안 뜬다 (빈 화면)

- `http://localhost:5173` 으로 접속했는지 확인하세요. `127.0.0.1:5173` 은
  Vite 8 이 점유하지 않으며, 다른 앱이 이미 쓰고 있을 수 있습니다.
- 포트 충돌 시 `frontend/vite.config.ts` 의 `server.port` 를 바꾸세요.

### 시리얼 포트를 못 연다 (권한 / 장치가 없음)

- **Linux**: 사용자 그룹에 추가 — `sudo usermod -aG dialout $USER` (재로그인 필요)
- **macOS**: `/dev/tty.usbserial-*` 같은 이름이 OS 마다 다릅니다.
  `curl http://127.0.0.1:8710/api/serial/ports` 로 실제 포트 이름을 확인하세요.
- **장치가 없음**: 테스트 단계에서는 **시뮬레이터를 켜 두세요**.
  Tab 5 의 "Data Source" 패널, 또는 Tab 1 상단 상태 바의 스위치로 켤 수 있습니다.
- 시뮬레이터를 끄면 백엔드가 설정된 포트를 열고 실수신을 시작합니다 ([3.5](#35-시뮬레이터) 참고).
  열기에 실패하면 `GET /api/serial/status` 의 `status: "error"` 와 `last_error` 에 사유가 남고,
  백오프 간격으로 계속 재시도합니다.
- 프레임은 들어오는데 값이 안 바뀐다면 `frames_bad` / `bytes_dropped` 를 확인하세요.
  보드레이트·패리티 불일치나 배선 노이즈면 이 값들이 계속 증가합니다.

### 시뮬레이터를 껐다가 안 켜진다

- Tab 5 의 스위치는 `POST /api/serial/simulator` 로 **DB에도 저장**합니다
  (`serial_configs.simulator`). 서버 재시작 후에도 같은 상태로 복귀합니다.
- 수신이 멈춘 것은 WS 연결이 아니라 백엔드 시뮬레이터가 꺼진 경우입니다.
  `curl http://127.0.0.1:8710/api/stats` 의 `simulator` 필드를 확인하세요.

### 기기가 계속 오프라인으로 뜬다

- 기기는 마지막 프레임 수신 후 `ONLINE_TIMEOUT_S`(8초) 안에 다시 프레임을
  받아야 온라인으로 표시됩니다.
- 시뮬레이터가 꺼져 있거나 포트가 열리지 않으면 전부 오프라인이 됩니다.
- 수신 주기와 WS 방송 주기가 달라(0.45초 / 0.3초) **연속 스냅샷 2회차에
  `total_packets` 차이가 0일 수 있습니다.** 스트림 단절 판단은 단일 차분 대신
  여러 스냅샷을 합산하세요.

### 관계 링크가 깜빡인다

- 히스테리시스(dead-band)가 적용되어 있습니다. 그래도 임계값 근처에서
  간헐적으로 전환된다면 `backend/app/engine.py` 의 `RELATION_MARGIN_RATIO` /
  `RELATION_MARGIN_MIN` 값을 키우세요.
- `backend/scripts/relation_verify.py` 로 전환 간격을 계측할 수 있습니다.

### DB를 처음 상태로 되돌리고 싶다

- Tab 5 → "Database Management" → **초기 시드로 복원** (확인 다이얼로그 통과)
- 또는 `curl -X POST http://127.0.0.1:8710/api/db/reset`
- 백업은 `curl -OJ http://127.0.0.1:8710/api/db/backup`

---

## 9. 디렉터리 구조

```
fieldmon/
├── README.md                     ← 이 문서 (프로젝트 전체 안내)
├── docker-compose.yml            # backend + frontend + prometheus + loki + promtail + grafana
├── docker-compose.hardware.yml    # RS-485 실기기 연결 오버레이 (Linux 전용)
├── backend/
│   ├── app/
│   │   ├── main.py               # 앱 수명주기 · 수신 파이프라인 · WS 브로드캐스트
│   │   ├── routes.py             # REST + WebSocket 라우트 (+ /metrics)
│   │   ├── engine.py             # 프레임 · CRC16 · 디코딩(바이트 순서·비트) · 관계 평가
│   │   ├── codec.py              # 데이터 타입 길이 · 바이트 순서 규칙
│   │   ├── drivers/              # I/O 드라이버 — modbus(코덱) · modbus_master(RTU/TCP) · modbus_slave(가상)
│   │   ├── metrics.py            # Prometheus 지표 + 구조화 프레임 로그 (관측성)
│   │   ├── serial_reader.py      # fieldmon 드라이버 — 자체 프레임 수동 수신 (자동 재연결)
│   │   └── db.py                 # SQLite 스키마 + 마이그레이션 + 시드 데이터
│   ├── scripts/                  # smoke_test · verify_runtime · ws_check · modbus_slave_sim(가상 Modbus TCP 슬레이브)
│   ├── tests/                    # test_engine · test_api · test_modbus · test_serial_reader · test_hardening …
│   ├── requirements.txt          # 런타임 의존성
│   ├── requirements-dev.txt      # 개발/테스트 의존성
│   ├── README.md                 # 백엔드 전용 상세 문서
│   └── data/                     # fieldmon.db (git 제외)
├── deploy/                       # 관측성 스택 설정 (compose 가 마운트)
│   ├── prometheus/prometheus.yml       # 5초 스크레이프 설정
│   ├── loki/loki.yml                   # 단일 바이너리 설정
│   ├── promtail/config.yml             # docker_sd → job="fieldmon"
│   └── grafana/provisioning/
│       ├── datasources/datasources.yml # Prometheus + Loki 데이터소스
│       └── dashboards/fieldmon.json    # FieldMon Overview 대시보드
└── frontend/
    ├── src/
    │   ├── App.tsx               # 5탭 라우팅 (Zustand 상태 기반)
    │   ├── store.ts              # 전역 스토어 · WS 소켓 · REST 클라이언트
    │   ├── settingsStore.ts      # Tab 5 스토어
    │   ├── mapperStore.ts        # Tab 2/3 스토어
    │   ├── types.ts              # 백엔드 응답 모델 (snake_case)
    │   ├── tabs/                 # MonitorTab · DevicesTab · RelationsTab · TwinTab · SettingsTab
    │   ├── components/           # UI 컴포넌트 (mapper / relations / settings / three)
    │   └── lib/                  # 바이트 해석 · 관계 요약 · 포맷 유틸
    ├── docs/                     # 스크린샷
    └── package.json
```

---

## 라이선스

내부 프로젝트 — Fieldbus Monitoring Framework.
