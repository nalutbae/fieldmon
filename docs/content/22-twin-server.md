---
title: 22. 트윈 서버 패턴 — 시뮬레이션과 실제 PLC 섀도
nav: 22. 트윈 서버 (패턴 B)
group: 디지털 트윈 제작 (개발자)
description: 물건 흐름·시퀀스를 재현하는 트윈 서버 — 레지스터 맵 단일 약속, sim/plc 두 모드, 스냅샷 프로토콜, 클라이언트 모듈, 배포와 리허설
---

# 22. 트윈 서버 패턴 — 시뮬레이션과 실제 PLC 섀도

패턴 B 는 브라우저 밖의 **트윈 서버** 가 설비 상태를 만들고(시뮬레이션) 또는 실제 PLC 를 읽어(섀도) 스냅샷을 보내는 구조입니다.
LINK 분류기 SCADA(16기기 · 178포인트 · 로봇 4대 · 서보 2축)에 적용한 구조를 일반화했습니다.

## 언제 필요한가

| 요구 | 패턴 A 로 되나 | 이유 |
|---|---|---|
| 물건 하나하나의 흐름·정체(색·판정)를 보여 준다 | 아니오 | 텔레메트리는 "현재값" 이지 "누가 어디 있는지" 가 아니다 |
| 300ms 보다 빠른 동작 순서 (실린더·로봇 시퀀스) | 아니오 | 스냅샷 주기보다 빠른 변화는 사라진다 |
| 설비 완성 전에 PLC 프로그램과 화면을 함께 시운전 | 아니오 | 값을 흉내 내는 시뮬레이터가 아니라 PLC 논리를 돌려야 한다 |
| 회전·수위·온도·램프 같은 상태 표시 | **예** | 패턴 A 가 더 단순하다 |

## 구조

{{svg: twin-patterns.svg}}

| 구성 | 역할 |
|---|---|
| 트윈 서버 | **sim 모드**: 소프트 PLC + 설비 모델로 가상 운전, PLC 의 이더넷 모듈처럼 Modbus TCP 서버를 연다. **plc 모드**: 실제 PLC 를 폴링해 트윈(섀도)을 움직인다. 어느 모드든 WebSocket 으로 스냅샷을 보낸다 |
| fieldmon 백엔드 | 같은 레지스터 맵으로 **sim 모드의 트윈 서버** 또는 **실제 PLC** 를 폴링 — SCADA 는 어느 쪽이든 실제 PLC 처럼 읽는다 |
| 트윈 모듈 (`kind: 'server'`) | 서버 스냅샷을 보간해 그리고, `ctx` 로 SCADA 값·선택·머리를 공유한다 |
| 레지스터 맵 (JSON) | 위 셋과 PLC 프로그램이 함께 쓰는 **단일 약속** |

핵심은 **시뮬레이션과 실제가 같은 경로를 쓴다**는 점입니다. 설비가 완성되면 "트윈 서버가 흉내 내던 PLC 자리" 에 실제 PLC 가 들어갈 뿐, 화면·SCADA·주소표는 그대로입니다.

## 레지스터 맵과 서버

트윈 서버·FieldMon·PLC 프로그램은 **레지스터 맵 JSON 하나**를 함께 씁니다. 맵의 형식·설계 규칙·검증 도구는 [23장](23-twin-interface.md)에 있고,
서버 쪽에서 지킬 것은 세 가지입니다.

| 할 일 | 방법 |
|---|---|
| 같은 JSON 을 읽는다 | 서버 빌드에 맵 파일을 그대로 포함 (`import map from '…/register_map.json'`) — 복사본을 두지 않는다 |
| sim 모드: 모든 `src` 를 채운다 | `src` 키마다 값을 꺼내는 함수 표(`{ 'plc.flags': s => bits(...), 'rob.0.x': s => ... }`) — **서버 시작 시 맵의 모든 `src` 가 구현됐는지 검사**하고 빠지면 시작하지 않는다 |
| plc 모드: 맵으로 해석한다 | 읽은 레지스터를 맵의 `type`·`scale`·`bit` 로 해석해 트윈에 반영 — FieldMon 과 같은 규칙 (`regmap verify` 로 대조) |

sim 모드의 값은 **실제 설비에서 그 값이 오는 경로**를 따라 꺼냅니다. 예를 들어 현장 PLC 값이 메인 PLC 를 거쳐 공개되는 구조라면, 시뮬레이션 안에서도 메인 PLC 가 가진 사본에서 꺼냅니다 —
그래야 PLC 간 링크가 끊겼을 때 SCADA 값이 실제처럼 멈춥니다.

## 두 가지 모드

### sim — 가상 운전

- 소프트 PLC(설비 PLC 프로그램을 코드로 옮긴 것)와 설비 모델(벨트·실린더·센서·로봇)을 10ms 고정 스텝으로 돌립니다.
- 레지스터 맵대로 값을 채워 **Modbus TCP 서버** 로 공개합니다 — PLC 이더넷 모듈 역할. fieldmon 은 이것을 실제 PLC 처럼 폴링합니다.
- 통신 경로도 흉내 냅니다. 예: 현장 PLC 값이 상위 PLC 를 거쳐 공개되는 구조라면, 그 링크가 끊겼을 때 SCADA 값이 멈추는 것까지 재현합니다.
- "가상 작업자"(자동 시작·투입·비우기) 옵션을 두면 데모와 장시간 시험이 쉬워집니다.

### plc — 실제 PLC 섀도

실제 PLC 를 100ms 정도로 폴링(읽기 영역을 125워드 단위로 나눠 FC03)하고 트윈을 움직입니다. 소프트 PLC 는 돌리지 않습니다.

| 종류 | 방법 |
|---|---|
| 그대로 반영 | I/O 이미지, 상태·알람·실적, 로봇 좌표·흡착, 서보 위치, 계측값 |
| 설비 모델로 재현 | 물건 흐름 — **실제 출력 코일** 로 벨트·스토퍼·푸셔 모델을 구동 |
| 센서로 보정 | 리드스위치 ↔ 실린더 위치, 박스·트레이 센서 ↔ 물건 유무, PLC 기록(FIFO 길이 등) ↔ 모델 |
| 불일치 보고 | 트윈 센서 ≠ 실제 센서가 0.6초 넘게 계속되면 목록에 올린다 → 배선·맵 점검 도구가 된다 |

명령(시작·정지 등)은 섀도 모드에서 **명령 레지스터 쓰기** 로 실제 PLC 에 전달하고, 블록 투입·고장 주입 같은 시뮬레이션 전용 조작은 잠급니다.

## 스냅샷 프로토콜

브라우저 ↔ 트윈 서버는 같은 오리진의 WebSocket(예: `/sim/ws`)으로 JSON 을 주고받습니다.

| 방향 | 메시지 | 내용 |
|---|---|---|
| 서버 → | `{ t: 'hello', info }` | 버전·모드(sim/plc)·주기 |
| 서버 → | `{ t: 'snap', s }` | 상태 스냅샷 — 10~30Hz (LINK: 20Hz, 약 15 KB) |
| → 서버 | `{ t: 'cmd', id, op, args }` | 조작 명령 |
| 서버 → | `{ t: 'ack', id, err }` | 명령 결과 (`err` 가 없으면 성공) |

- **스냅샷은 "그리기에 필요한 것만"** — 물건 목록은 `[id, x, y, z, 색, 크기]` 같은 튜플 배열로, 로그는 바뀔 때만 싣습니다.
- **보간**: 클라이언트는 스냅샷을 버퍼에 쌓고 **100ms 늦게** 재생하며 두 스냅샷 사이를 보간합니다 (물건 위치·로봇 좌표·실린더·서보). 받은 값 사이만 보간하고 앞질러 예측하지 않습니다.
- **명령**: `id` 로 응답을 짝짓고 5초 안에 `ack` 가 없으면 실패로 처리합니다.
- **재연결**: 끊기면 지수 백오프로 다시 붙고, 머리 칩을 `연결 끊김` 으로 바꿉니다. 끊긴 동안 트윈은 멈춘 상태로 회색 표시합니다.

## 클라이언트 모듈 뼈대

```ts
const twin: TwinModule = {
  id: 'my-line', title: '우리 라인', version: '1.0.0', kind: 'server', contract: 1,
  async mount(ctx) {
    const stage = createStage(ctx.host, { camera: [6, 5, 7] })
    const world = buildWorld(stage)                          // 모델 배치 (20장)
    const url = new URL('/sim/ws', location.href)            // 같은 오리진 — 주소 하드코딩 금지
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'

    const buffer: Snap[] = []
    let ws: WebSocket | null = null
    let retry = 1000
    const connect = () => {
      if (ctx.signal.aborted) return
      ws = new WebSocket(url)
      ws.onopen = () => { retry = 1000; chips('연결', 'green') }
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data)
        if (m.t === 'snap') { buffer.push({ at: performance.now(), s: m.s }); if (buffer.length > 30) buffer.shift() }
      }
      ws.onclose = () => { chips('끊김', 'red'); if (!ctx.signal.aborted) setTimeout(connect, (retry = Math.min(retry * 1.8, 15000))) }
    }
    const chips = (v: string, tone: TwinTone) => ctx.setChips([{ id: 'server', label: '트윈 서버', value: v, tone }])
    ctx.signal.addEventListener('abort', () => ws?.close())
    connect()

    stage.onFrame(() => {
      const t = performance.now() - 100                       // 100ms 늦게 재생
      const [a, b] = bracket(buffer, t)                       // t 를 감싸는 두 스냅샷
      if (a && b) world.apply(a.s, b.s, (t - a.at) / (b.at - a.at))
    })
    stage.onClick((hit) => ctx.selectDevice(deviceIdFor(hit?.key, ctx)))   // 3D 장치 키 → fieldmon 기기

    return { dispose: () => stage.dispose(), focusDevice: (id) => world.focus(keyFor(id, ctx)) }
  },
}
```

- 3D 장치와 fieldmon 기기는 **장치 키 ↔ 국번 표** 로 잇습니다 (`{ R1: 7, R2: 8, conveyor: 3 }`). 정보 카드에 `ctx.sample()` 로 SCADA 값을 함께 보여 주면, 운전원이 "트윈 값" 과 "SCADA 가 읽은 값" 을 한 화면에서 대조할 수 있습니다.
- 기존 단독 3D 앱을 넣는 경우에는 그 앱을 `mountApp(host, options) → { dispose }` 형태로 바꾸고 모듈의 `mount` 가 그것을 부르게 합니다 ([24장](24-twin-deploy.md#기존-3d-앱을-넣을-때)).

### 기존 3D 앱을 감싸는 어댑터

설비 트윈 앱을 단독 실행용으로 따로 만들었다면(17장의 권장 구조), FieldMon 모듈은 얇은 어댑터입니다.
앱은 `mountApp(host, options)` 로 원격 모드(서버 스냅샷)로 뜨고, 모듈은 선택·SCADA 값·머리 칩만 이어 줍니다.

```ts
import { mountApp } from '@plant3d/app'                     // Vite 별칭으로 앱 소스를 그대로 빌드에 포함 (24장)
import type { TwinModule } from '../types'

/** 3D 장치 키 ↔ FieldMon 국번 — 장치 대장의 fieldmon.slave 에서 만든다 */
const KEY_TO_SLAVE: Record<string, number> = { xbc: 1, xbm: 2, conv1: 3, R1: 7, R2: 8 }

const twin: TwinModule = {
  id: 'my-line', title: '우리 라인', version: '1.0.0', kind: 'server', contract: 1,
  mount(ctx) {
    const app = mountApp(ctx.host, {
      mode: 'remote',                                         // 서버 스냅샷으로 움직인다 (같은 오리진 /sim/ws)
      embedded: true,
      onSelect: (key) => {                                    // 3D 클릭 → FieldMon 선택
        const slave = key ? KEY_TO_SLAVE[key] : undefined
        ctx.selectDevice(slave ? ctx.device(slave)?.id ?? null : null)
      },
      infoExtra: (key) => scadaTable(ctx, KEY_TO_SLAVE[key]), // 정보 카드에 FieldMon 이 폴링한 값 (ctx.sample)
    })
    const timer = setInterval(() => {                         // 서버 연결·모드를 머리 칩으로
      const r = app.remote
      ctx.setChips([
        { id: 'server', label: '트윈 서버', value: r?.status === 'open' ? '연결' : '끊김', tone: r?.status === 'open' ? 'green' : 'red' },
        { id: 'src', label: '데이터', value: r?.sim.source === 'plc' ? '실제 PLC' : '시뮬레이션', tone: 'violet' },
      ])
    }, 500)
    return {
      dispose: () => { clearInterval(timer); app.dispose() },
      focusDevice: (id) => {                                  // 외부 선택 → 3D 강조
        const d = ctx.data().devices.find((x) => x.id === id)
        const key = Object.keys(KEY_TO_SLAVE).find((k) => KEY_TO_SLAVE[k] === d?.slave_address)
        if (key) app.select(key)
      },
    }
  },
}
export default twin
```

이 구조라면 앱 쪽 화면(운전·시퀀스·I/O 탭, HMI 패널)은 그대로 쓰고, FieldMon 의 선택·알람·태그와 한 화면에서 이어집니다.

## 명령 경로

```
트윈 버튼 ─(확인 창)→ ctx.write(국번, 명령주소, 코드) → fieldmon /api/io/write → Modbus FC06 → PLC
                                                              (sim 모드: 트윈 서버의 Modbus 서버)
PLC: 매 스캔 명령 레지스터 ≠ 0 → HMI 버튼과 같은 루틴 실행 → 0 으로 되돌림 → 처리 코드를 2초간 메아리
```

- 명령은 **코드 쓰기** 하나로 통일합니다 (비트 여러 개를 직접 쓰지 않는다). PLC 가 받은 뒤 0 으로 되돌리므로 SCADA 는 0 이 된 것으로 수신을 확인합니다.
- 안전 조건(비상정지·수동 모드 중 시작 무시 등)은 PLC 가 판단합니다.

## 배포 구성

Docker Compose 로 세 서비스를 묶고, 실제 설비 연동은 **오버레이 파일** 로 전환합니다.

| 파일 | 내용 |
|---|---|
| `docker-compose.yml` | `twin-server`(sim, Modbus :5020 공개) · `backend`(데이터셋 폴링 대상 = twin-server) · `frontend`(nginx: `/api` `/ws` → backend, `/sim` → twin-server) |
| `docker-compose.plc-test.yml` | **리허설** — `plc-emulator`(sim 모드 트윈 서버)를 PLC 자리에 두고, twin-server 는 plc 모드로 그것을 읽고, backend 도 그것을 폴링 |
| `docker-compose.plc.yml` | **실제 PLC** — twin-server 는 plc 모드(`PLC_HOST`), backend 의 폴링 대상도 실제 PLC. 시뮬레이터 Modbus 포트는 닫는다 |

```bash
docker compose up -d --build                                                   # 가상 운전
docker compose -f docker-compose.yml -f docker-compose.plc-test.yml up -d      # 실제 PLC 리허설
PLC_HOST=192.168.0.10 docker compose -f docker-compose.yml -f docker-compose.plc.yml up -d   # 실제 설비
```

fieldmon 백엔드의 데이터셋 폴링 대상은 환경변수로 덮어쓰게 해 두면(예: `LINK_MODBUS_HOST` · `LINK_MODBUS_PORT`), 오버레이만 바꿔 전환할 수 있습니다.
nginx 는 컨테이너가 다시 만들어져도 따라가도록 Docker DNS 를 요청마다 다시 찾게 설정합니다 ([24장](24-twin-deploy.md#docker-와-nginx)).

## 검증

| 시험 | 방법 | 통과 기준 |
|---|---|---|
| 소프트 PLC 회귀 | 헤드리스 시나리오 (정상 흐름, 센서 단선, 통신 단선, 비상정지 → 복귀) | 시나리오별 기대 결과 |
| sim 모드 서버 | Modbus 로 맵 전체 읽기, 명령 쓰기 → 상태 변화, WS 스냅샷 수신 | 모두 통과 |
| plc 모드 (섀도) | 가짜 PLC(sim) + 섀도(plc) 를 띄우고 20초 비교 | 로봇·서보 오차가 폴링 지연 범위, 출력 코일 대부분 일치, 섀도에서 보낸 정지 → 가짜 PLC 정지 |
| 리허설 | `plc-test` 오버레이 | 트윈 "실제 PLC 연동" · SCADA 16/16 · 명령 왕복 |
| 실제 PLC | Modbus 도구로 단독 읽기 → `plc` 오버레이 | 하트비트 증가, 불일치 목록 비어 있음 |

## 사례 — LINK 분류기

| 항목 | 값 |
|---|---|
| 설비 | 컨베이어 2 · 로드셀 · 카메라 2 · 로봇 4 · 서보 2축 · 실린더 7 · PLC 2대 (현장 PLC ↔ 메인 PLC RS232C) |
| 레지스터 맵 | 16기기 × 20워드, D03000~D03306 + 명령 D03900, 178포인트 |
| 트윈 서버 | Node (TypeScript) — sim: 소프트 PLC 2대 + 설비 모델, Modbus :5020 / plc: 100ms 폴링 섀도 |
| 스냅샷 | 20Hz · 약 15 KB, 100ms 지연 보간 |
| 화면 | 기존 단독 3D 앱을 `mountApp` 으로 바꿔 Digital Twin 탭에 임베드, 정보 카드에 SCADA 포인트값 |
| 배운 것 | 맵을 한 파일로 둔 덕에 SCADA·트윈·PLC 문서가 어긋나지 않았다 / 섀도의 "불일치 목록" 이 배선 점검 도구가 된다 / 리허설 오버레이로 PLC 없이 실제 경로를 검증할 수 있다 / nginx 업스트림 IP 캐시로 오버레이 전환 후 502 — 동적 DNS 재조회로 해결 |
