---
title: 18. 트윈 모듈 규격
nav: 18. 트윈 모듈 규격
group: 디지털 트윈 제작 (개발자)
description: TwinRegistration · TwinModule · TwinContext · TwinHandle — 등록, 수명 주기, 데이터·선택·머리·명령 API, 테스트 훅
---

# 18. 트윈 모듈 규격 (Twin Module Contract v1)

FieldMon 과 트윈 모듈 사이의 약속입니다. 정의는 `frontend/src/twins/types.ts` 에 있고, 이 장은 그 설명서입니다.
모듈은 이 규격만 지키면 React · 스토어 · 백엔드 구조를 몰라도 됩니다.

{{svg: twin-lifecycle.svg}}

## 등록 (TwinRegistration)

`registry.ts` 의 `TWIN_REGISTRY` 배열에 항목을 추가합니다.

```ts
{
  id: 'my-plant',                   // 모듈 id 와 같게 (영문 소문자·숫자·하이픈)
  title: '우리 공장',                // 보기 막대 버튼 이름
  description: '1공장 조립 라인',     // 버튼 툴팁·트윈 머리 부제
  datasets: ['my-plant'],           // 이 트윈을 쓸 데이터셋 프로파일 id
  load: () => import('./my-plant'), // 반드시 동적 import
}
```

| 필드 | 필수 | 설명 |
|---|---|---|
| `id` | ● | 모듈 id. 주소 `?twin=<id>`, 테스트 id `twin-view-<id>` 에 쓰입니다 |
| `title` | ● | 보기 막대 버튼 이름 |
| `load` | ● | `() => import('./폴더')`. 정적 import 를 쓰면 three.js 와 모델이 첫 화면 번들에 섞입니다 |
| `datasets` | | 맞는 데이터셋 id 목록 (`GET /api/datasets` 의 `current`) |
| `matchDevices` | | `(devices) => boolean` — 데이터셋 id 가 없을 때(직접 만든 DB) 기기 구성으로 판단 |
| `example` | | `true` 면 자동으로 열리지 않고 보기 막대에만 나옵니다 |
| `priority` | | 여러 모듈이 맞을 때 기본으로 열 순서 (큰 값 우선) |
| `description` | | 설명 |

### 어느 보기가 열리나

1. 주소에 `?twin=<id>` 가 있으면 그 모듈 (데이터셋과 무관 — 데모·자동 시험용)
2. 사용자가 이 데이터셋에서 마지막으로 고른 보기 (브라우저에 저장)
3. 현재 데이터셋에 맞는 모듈 중 `example` 이 아닌 것 (`priority` 순)
4. 없으면 기본 **기기 배치 뷰**

맞는 모듈이 하나라도 있으면 탭 위에 **보기** 막대가 나오고, 사용자는 언제든 기기 배치 뷰로 돌아갈 수 있습니다.

## 모듈 (TwinModule)

모듈 폴더의 `index.ts` 는 `TwinModule` 을 **기본 내보내기**로 둡니다.

```ts
const twin: TwinModule = {
  id: 'my-plant',
  title: '우리 공장',
  version: '1.0.0',        // 모듈 자체 버전 (semver)
  kind: 'telemetry',       // 'telemetry' = 패턴 A, 'server' = 패턴 B
  contract: 1,             // 따르는 규격 버전
  async mount(ctx) {
    // ctx.host 안에 그리고, 정리 방법을 돌려준다
    return { dispose() {} }
  },
}
export default twin
```

`mount` 는 비동기여도 됩니다 (모델 내려받기 등). 그동안 트윈 영역에는 "트윈 불러오는 중…" 이 보이고,
예외를 던지면 오류 패널(메시지 · **다시 시도** · **기기 배치 뷰로**)이 나옵니다.

!!! warning "mount 가 실패해도 정리되게"
    `mount` 안에서 무대를 만든 뒤 모델 로드가 실패하면, 던지기 전에 만든 것을 정리하세요.
    (`try { ... } catch (e) { stage.dispose(); throw e }`) 프레임워크는 실패한 모듈의 `ctx` 와 트윈 영역 DOM 은 지우지만, 모듈이 만든 WebGL 자원은 알 수 없습니다.

## 컨텍스트 (TwinContext)

`mount(ctx)` 로 받는 창구입니다.

### 데이터

| API | 반환 | 설명 |
|---|---|---|
| `ctx.data()` | `TwinData` | 지금 데이터. 같은 스냅샷이면 같은 객체를 돌려주므로 프레임마다 불러도 됩니다 |
| `ctx.onData(fn)` | 해제 함수 | 스냅샷이 올 때마다(기본 300ms) `fn(data)`. 라벨·상태색처럼 **값이 바뀔 때만** 할 일에 씁니다 |
| `ctx.sample([국번, '이름'])` | `PointSample` | 포인트 하나의 현재값. 바인딩·애니메이션의 기본 입력 |
| `ctx.device(국번)` | `Device \| undefined` | 기기 (이름·좌표·온라인·알람 수·값 목록) |
| `ctx.tag('태그 이름')` | `TagLive \| undefined` | 태그 현재값·품질·알람 ([7장](07-tags.md)) |
| `ctx.validate(refs)` | `string[]` | 포인트 참조 목록 중 데이터셋에 없는 것. 빈 배열이면 정상 |

`TwinData`

| 필드 | 뜻 |
|---|---|
| `ts` | 서버가 스냅샷을 만든 시각 (epoch 초) |
| `receivedAt` | 브라우저가 받은 시각 (`Date.now()` ms) |
| `devices` | 기기 목록 — `slave_address` · `name` · `pos_x/y/z` · `online` · `alarms` · `values[]` |
| `relations` | 지금 조건이 성립한 관계 ([6장](06-relations.md)) — `source_device_id` · `target_device_id` · `color` |
| `tags` | 태그 현재값 |
| `driver` | I/O 드라이버 상태 (프로토콜 · 연결 · 폴링 주기) |
| `simulator` | 내장 시뮬레이터 가동 여부 |

`PointSample`

| 필드 | 뜻 |
|---|---|
| `value` | 표시 단위 값(스케일 적용). 기기·포인트가 없거나 아직 값이 없으면 `null` |
| `unit` · `alarm` | 단위, 알람 상태 (`'high'` · `'low'` · `null`) |
| `found` | 기기와 포인트 이름이 데이터셋에 있는가 |
| `online` | 기기 온라인 (최근 8초 안에 수신) |
| `stale` | **값을 믿을 수 없음** — 기기 오프라인 또는 스냅샷이 3초 넘게 끊김. 트윈은 멈춤·회색으로 보여야 합니다 |
| `deviceId` | 기기 DB id (선택 연결용, 바인딩 키로 쓰지 말 것) |

### 선택

| API | 설명 |
|---|---|
| `ctx.selectedDeviceId()` | 현재 선택 기기 id (없으면 `null`) |
| `ctx.selectDevice(id)` | 3D 에서 기기를 눌렀을 때. 같은 id 를 다시 주면 해제, `null` 이면 해제 |

선택은 라이브 모니터·기기 매퍼와 공유됩니다. 선택이 바뀌면(트윈 안의 클릭 포함) 프레임워크가 `handle.focusDevice(id)` 를 부릅니다.
그래서 모듈의 강조·카메라 이동 코드는 `focusDevice` 한 곳에만 두면 됩니다.

### 트윈 머리 (칩·버튼·점검)

트윈 머리에는 표준 칩 **온라인 · 알람 · 데이터** 가 항상 있고, 모듈이 칩과 버튼을 더할 수 있습니다.

```ts
ctx.setChips([
  { id: 'server', label: '트윈 서버', value: '연결', tone: 'green' },
  { id: 'mode', label: '데이터', value: '실제 PLC', tone: 'violet', title: 'plc-01:502 · 100ms' },
])
ctx.setActions([
  { id: 'labels', label: '라벨 끄기', run: () => toggleLabels() },
  { id: 'stop', label: '정지', tone: 'danger', confirm: '라인을 정지할까요?', run: () => ctx.write(2, 900, 2) },
])
ctx.reportIssues('layout', ['노드 "pump.rotor" 없음'])   // 빨간 "점검" 칩 (빈 배열이면 지움)
```

| API | 설명 |
|---|---|
| `setChips(chips)` | 칩 전체를 바꿉니다. 상태가 바뀔 때만 부르세요 (스냅샷마다 같은 값을 다시 넣지 않기) |
| `setActions(actions)` | 버튼 전체를 바꿉니다. `run` 이 Promise 면 끝날 때까지 버튼이 잠기고, 실패하면 오류 토스트가 뜹니다 |
| `reportIssues(source, issues)` | 설정 문제 보고 — 머리에 빨간 **점검** 칩. `bind()` 는 노드·포인트 오타를 `'bindings'` 로 자동 보고합니다 |
| `toast(message, tone)` | 알림 (`'success'` · `'error'` · `'info'`) |

칩 색(`tone`): `cyan` 정보 · `green` 정상/연결 · `amber` 주의 · `red` 이상 · `violet` 모드·출처 · `slate` 비활성.

### 명령 (쓰기)

`ctx.write(slave, address, value | values)` 는 백엔드의 `POST /api/io/write` 로 Modbus 레지스터를 씁니다 (FC06, 여러 값이면 FC16).

!!! danger "명령 규칙"
    - 설비를 움직이는 명령은 `setActions` 의 `confirm` 으로 **반드시 확인**을 받습니다.
    - 인터록(비상정지·수동 모드·문 열림 등)은 **PLC 가 최종 판단**합니다. 트윈 버튼은 요청일 뿐입니다.
    - 명령 레지스터는 PLC 가 처리 후 0 으로 되돌리는 "코드 쓰기" 방식을 권장합니다 ([22장](22-twin-server.md#명령-경로)).

FieldMon 1.0 백엔드에는 쓰기 API 가 없어서 `ctx.write` 는 "쓰기 API 가 없습니다" 오류를 던집니다.
쓰기가 필요한 프로젝트는 백엔드에 Modbus 쓰기를 추가해야 합니다 — [24장](24-twin-deploy.md#명령-쓰기-기능-추가).

### 기타

| API | 설명 |
|---|---|
| `ctx.host` | 그릴 영역 (`div`). 크기는 바뀔 수 있습니다 — `createStage` 가 따라갑니다 |
| `ctx.module` | `{ id, title }` |
| `ctx.signal` | 모듈이 해제될 때 abort 되는 `AbortSignal`. `fetch(url, { signal })`, WebSocket 닫기에 연결하세요 |
| `ctx.log(...)` | `[twin:<id>]` 접두어가 붙는 콘솔 로그 |

## 핸들 (TwinHandle)

`mount` 가 돌려주는 객체입니다.

| 메서드 | 필수 | 언제 불리나 | 할 일 |
|---|---|---|---|
| `dispose()` | ● | 탭·보기 전환, 데이터셋 변경 | 렌더 루프·리스너·타이머·WebGL 자원을 모두 정리 |
| `focusDevice(id)` | | 선택 기기가 바뀔 때 (`null` = 해제), 마운트 직후 이미 선택이 있으면 1회 | 강조, 카메라 이동 |
| `resetView()` | | 머리의 **시점** 버튼 | 시작 시점으로 |

## 수명 주기 규칙

- **한 번에 하나.** 같은 탭에 모듈은 하나만 마운트됩니다. 보기를 바꾸면 이전 모듈의 `dispose()` 가 먼저 불립니다.
- **다시 마운트될 수 있다.** 탭을 오가면 `mount` 가 여러 번 불립니다. 모듈 최상위(파일 스코프)에 장면·상태를 두지 마세요. 내려받은 모델 캐시처럼 **재사용해도 안전한 것만** 파일 스코프에 둡니다 (`loadModel` 이 그렇게 합니다).
- **WebGL 컨텍스트는 유한하다.** 브라우저는 컨텍스트를 16개 안팎만 허용합니다. `createStage().dispose()` 는 컨텍스트를 강제로 반납합니다.
- **ctx 밖을 건드리지 않는다.** `document` 이벤트·전역 CSS·다른 탭의 DOM 은 금지입니다. 키보드 단축키가 필요하면 `ctx.host` 에 `tabIndex` 를 주고 거기서 받습니다.

## 버전 정책

- 지금 규격은 `TWIN_CONTRACT_VERSION = 1` 입니다. 모듈은 `contract: 1` 을 적습니다.
- 필드·API **추가**는 같은 버전 안에서 합니다 (기존 모듈이 그대로 동작).
- 이름 변경·삭제·의미 변경이 필요하면 버전을 2 로 올리고, 프레임워크는 한동안 두 버전을 함께 지원합니다.
  버전이 다르면 콘솔에 `규격 버전 … ≠ 프레임워크 …` 경고가 나옵니다.

## 시험용 훅

자동 시험(Playwright 등)과 AI 에이전트가 화면을 확인할 때 씁니다.

| 훅 | 내용 |
|---|---|
| `?twin=<id>` | 데이터셋과 관계없이 그 모듈을 연다 (Digital Twin 탭으로 이동은 따로) |
| `[data-testid=twin-router]` | 탭 진입점 |
| `[data-testid=twin-view-<id>]` · `twin-view-generic` | 보기 막대 버튼 |
| `[data-testid=twin-host][data-twin=<id>][data-phase=ready]` | 마운트 완료 (`loading` · `ready` · `error`) |
| `[data-testid=twin-module-host]` | 모듈 영역 (`canvas` 가 이 안에) |
| `[data-testid=twin-issues]` | 점검 칩 (있으면 설정 문제) |
| `[data-testid=twin-action-<id>]` | 모듈 버튼 |
| `.fm-twin-label` | `stage.label()` 로 만든 라벨 |
| `window.__fmTwin` | 개발 모드(`npm run dev`)에서만 — `{ module, ctx, handle }` |
