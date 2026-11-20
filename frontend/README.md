# FieldMon Frontend

React 19 + TypeScript + Vite 8 + Tailwind CSS v4 + zustand 5 + lucide-react + three.

다크 산업 관제 콘솔. 백엔드(FastAPI, `127.0.0.1:8710`)와는 Vite dev 프록시로 통신한다.

## 실행

```bash
npm install
npm run dev      # http://localhost:5173
npm run build    # tsc -b && vite build
npm run lint     # oxlint
```

### WS 스모크 테스트

프록시 경유 WS(`/api`·`/ws` → 8710) 왕복을 브라우저 없이 검증한다.
백엔드 venv에 `websockets` 가 설치되어 있어야 한다(`backend/.venv`).

```bash
cd ~/Dev/nalutbae/fieldmon/frontend
npm run smoke:ws
# → 스냅샷 스키마 확인 후 "WS SMOKE OK"
```

> 스크립트는 `scripts/ws_smoke.py` 에 있고, URL 인자로 대상을 바꿀 수 있다
> (`python scripts/ws_smoke.py ws://127.0.0.1:8710/ws/telemetry`).

### 프록시 (vite.config.ts)

| 경로 | 대상 | 비고 |
|------|------|------|
| `/api` | `http://127.0.0.1:8710` | REST |
| `/ws`  | `ws://127.0.0.1:8710` | `ws: true` — 텔레메트리 스트림 |

> 포트 주의: `127.0.0.1:5173` (IPv4)은 다른 프로젝트가 점유 중일 수 있다.
> Vite가 여유 있는 주소(예: `[::1]:5173`)에 바인딩하므로 **`localhost:5173` 으로 접속**할 것.
> `http://127.0.0.1:5173` 로 접속하면 다른 앱이 열린다.

## 구조

```
src/
  types.ts              백엔드 스키마 타입 (스네이크케이스 유지 — 변경 금지)
  store.ts              zustand 스토어: WS 연결·자동 재연결·스냅샷·REST 헬퍼
  mapperStore.ts        zustand 스토어: Tab2(기기·포인트 매퍼)/Tab3(관계 빌더) 공용
  settingsStore.ts      zustand 스토어: Tab5(설정·DB 관리)
  lib/format.ts         값 포맷 헬퍼
  components/
    Sidebar.tsx         좌측 사이드바 (5탭)
    StatusBar.tsx       상단 상태 바 (연결상태·pps·온라인·알람·시뮬레이터)
    TabHeader.tsx       탭 공통 헤더 (제목·설명)
    DeviceCard.tsx      기기 카드
    MiniBar.tsx         미니 게이지 바
    RawHexConsole.tsx   Raw Hex 콘솔 (일시정지·클리어·필터)
    Form.tsx            라벨 + 컨트롤 + 힌트 필드 레이아웃 (폼 공용)
    Modal.tsx           범용 모달 (Tab2/3 편집 공용)
    ui.tsx              Led / Stat / SectionTitle 공용
    tabs.ts             탭 정의 (id·label·icon)
    mapper/             Tab2 — 기기 목록·포인트 테이블·추가/수정 폼·바이트 테스터
    relations/          Tab3 — 관계 목록·관계 폼
    settings/           Tab5 — 시리얼 설정·시뮬레이터·DB 관리 패널
    three/              Tab4 — three.js 씬 엔진·캔버스 래퍼·색상
  tabs/
    MonitorTab.tsx      Tab 1 — Live Monitor
    DevicesTab.tsx      Tab 2 — Devices (기기·포인트 매퍼)
    RelationsTab.tsx    Tab 3 — Relations (관계 빌더)
    TwinTab.tsx         Tab 4 — Digital Twin
    SettingsTab.tsx     Tab 5 — Settings
  App.tsx               사이드바 + 탭 전환 (react-router 없이 상태 기반)
scripts/
  ws_smoke.py           WS 프록시 스모크 테스트 (npm run smoke:ws)
```

## 스토어 계약 (F2 / F3 / F4 공통)

`src/store.ts` 에서 `useFieldMon` 을 import 한다.

### 상태

| 필드 | 타입 | 설명 |
|------|------|------|
| `status` | `'idle' \| 'connecting' \| 'open' \| 'reconnecting' \| 'closed'` | WS 연결 상태 |
| `devices` | `Device[]` | 스냅샷의 기기 목록 (온라인/측정값 포함) |
| `activeRelations` | `Relation[]` | **현재 조건을 만족하는** 활성 관계만 |
| `packets` | `Packet[]` | 누적 패킷 버퍼 (최신순, 최대 `PACKET_HISTORY_MAX`=300) |
| `totalPackets` | `number` | 서버 누적 패킷 수 |
| `packetsPerSecond` | `number` | 패킷/초 (최근 4초 롤링 윈도우 평균 — 스냅샷 주기 0.3s와 패킷 주기 0.45s가 어긋나 2회 차분만 쓰면 출렁임) |
| `simulator` | `boolean` | 시뮬레이터 가동 여부 |
| `uptimeS` | `number` | 백엔드 업타임(초) |
| `activeTab` | `TabId` | 현재 탭 (`'monitor'\|'devices'\|'relations'\|'twin'\|'settings'`) |
| `selectedDeviceId` | `number \| null` | 선택된 기기 (Tab4 → 상세 패널 연동용) |
| `packetsPaused` / `consoleFilter` | `boolean` / `string` | 콘솔 일시정지·필터 |

### 액션

| 액션 | 설명 |
|------|------|
| `connect()` / `disconnect()` / `reconnectNow()` | WS 수명 주기 (수동 재연결) |
| `setActiveTab(tab)` | 탭 전환 |
| `selectDevice(id \| null)` | 기기 선택 — Tab4 상세 패널이 이 값을 구독 |
| `toggleSimulator(enabled)` | `POST /api/serial/simulator` (낙관적 반영, 실패 시 롤백) |
| `setPacketsPaused(paused)` | 콘솔 일시정지 (스토어 accumulation 정지) |
| `setConsoleFilter(filter)` | 콘솔 텍스트 필터 |
| `clearPackets()` | 콘솔 버퍼 비우기 |

### 셀렉터

```ts
selectOnlineCount(state)        // 온라인 기기 수
selectAlarmCount(state)         // 알람 발생 점 총계
selectLatestValues(devices)     // Map<device_id, DataPointValue[]>
```

### REST 헬퍼 (store.ts)

`request<T>(path, init)` 래퍼 위에 도메인별 헬퍼가 있다. FastAPI의 `detail` 메시지를
`Error.message` 로 승격하므로 호출부에서 그대로 화면에 표시할 수 있다.

```ts
// 기기
getDevices()  createDevice(body)  updateDevice(id, body)  deleteDevice(id)
// 데이터 포인트
getDataPoints(deviceId?)  createDataPoint(body)  updateDataPoint(id, body)  deleteDataPoint(id)
// 관계
getRelations()  createRelation(body)  updateRelation(id, body)  deleteRelation(id)
// 로그·통계·설정
getLogs(limit, deviceId?)  getStats()  getSerialConfig()  updateSerialConfig(body)
getSerialPorts()  setSimulator(enabled)
```

> `/api/stats` 응답은 백엔드 B1 작업에서 필드가 확장될 수 있다(예: `alarms`,
> `devices_total`). `types.ts` 의 `Stats` 인터페이스를 함께 갱신할 것.

## WebSocket

- 엔드포인트: `/ws/telemetry` (프록시 경유). `VITE_WS_URL` 환경변수로 직접 지정 가능.
- 서버는 연결 즉시 스냅샷 1회 전송 후 0.3초 주기로 브로드캐스트한다.
- 클라이언트는 15초마다 `ping` 텍스트를 보내 연결을 유지한다.
- **자동 재연결**: 지수 백오프 (1초 → 1.8배 → 최대 15초) + 지터.
  `status` 가 `reconnecting` 이 되고 횟수가 표시되며, `재연결` 버튼으로 즉시 시도 가능.
- 수신 메시지는 `type === 'snapshot'` 인 것만 파싱한다.

## 스냅샷 스키마

```jsonc
{
  "type": "snapshot", "ts": 1795181970.8,
  "devices": [{
    "id": 1, "slave_address": 1, "name": "사출성형 펌프 A", "description": "...",
    "pos_x": 0, "pos_y": 0, "pos_z": 0, "mesh_id": "box",
    "online": true, "last_seen": 1795181970.8,
    "values": [{ "point_id": 1, "name": "토출 압력", "value": 13.5,
                 "unit": "bar", "alarm": null, "min": 1, "max": 25 }],
    "alarms": 0
  }],
  "active_relations": [{
    "id": 2, "source_point_id": 6, "target_point_id": 4,
    "description": "컴프레서 고압 → 냉각팬 가동", "color": "#f59e0b",
    "source_device_id": 3, "target_device_id": 2
  }],
  "packets": [{ "ts": 1795181971.2, "device": "냉각팬 1호기", "slave": 2,
                "hex": "7E 02 03 03 9B 03 12 B4 AF 7E", "summary": "팬 RPM=923.0rpm" }],
  "total_packets": 103, "simulator": true, "uptime_s": 142.5
}
```

`alarm` 은 `"high" | "low" | null`. `packets` 는 최신순(내림차순)이며 스냅샷에는
최근 30건만 담겨온다 — 스토어가 중복 제거 후 누적 버퍼로 합친다.

## 탭 구현 현황

| 탭 | id | 담당 | 상태 |
|----|----|------|------|
| Live Monitor | `monitor` | F1 | **구현 완료** |
| Devices | `devices` | F2 | **구현 완료** |
| Relations | `relations` | F2 | **구현 완료** |
| Digital Twin | `twin` | F3 | **구현 완료** |
| Settings | `settings` | F4 | **구현 완료** |

후속 탭은 `src/tabs/` 에 컴포넌트를 추가하고 `App.tsx` 의 분기에서 교체한다.
