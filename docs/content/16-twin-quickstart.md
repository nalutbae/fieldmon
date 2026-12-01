---
title: 16. Quick Start — 30분 만에 첫 트윈
nav: 16. 트윈 Quick Start
group: 디지털 트윈 제작 (개발자)
description: factory 데이터셋과 내장 시뮬레이터로 예제 트윈을 보고, 직접 트윈 모듈을 만들어 값으로 움직이고 선택을 연결하기
---

# 16. Quick Start — 30분 만에 첫 트윈

내장 시뮬레이터만으로 **예제 트윈 두 개를 보고**, **직접 트윈 모듈을 하나 만들어** 측정값으로 움직이고 3D 클릭과 기기 선택을 연결합니다.
장비·PLC·3D 모델 파일은 필요 없습니다.

!!! note "시작 전 확인"
    - FieldMon 소스가 있고 `frontend/src/twins/` 폴더가 있어야 합니다 (트윈 키트 적용).
    - Node.js 20 이상, Python 3.11 이상. 백엔드 가상환경은 [2장 설치](02-install.md#b-직접-설치)대로 만들어 둡니다.
    - 아래 명령은 저장소 최상위 폴더 기준입니다. Windows PowerShell 은 `$env:FIELDMON_DATA_DIR="..."` 처럼 환경변수를 씁니다.

## 1단계 — 개발 서버 띄우기 (5분)

터미널 두 개를 엽니다.

```bash
# ① 백엔드 — 빈 데이터 폴더로 띄우면 factory 데이터셋 + 시뮬레이터로 시작한다
cd backend
FIELDMON_DATA_DIR=./data-twin .venv/bin/uvicorn app.main:app --port 8710
#   Windows PowerShell:  $env:FIELDMON_DATA_DIR="./data-twin"; .venv\Scripts\uvicorn app.main:app --port 8710

# ② 화면 개발 서버 — 파일을 저장하면 바로 다시 불러온다
cd frontend
npm install
npm run dev
```

브라우저로 `http://localhost:5173` 을 엽니다. 상태 바에 **SIMULATOR** `가동 중`, 기기 `10/10` 이 보이면 준비가 끝났습니다.

## 2단계 — 예제 트윈 보기 (3분)

사이드바에서 **Digital Twin** 을 누르면 화면 위에 **보기** 막대가 나옵니다.

| 버튼 | 내용 |
|---|---|
| **기기 배치 뷰** | 9장의 기본 화면 (모든 데이터셋 공통) |
| **Hello Twin** <small>예제</small> | 기기마다 상자 하나, 냉각팬 날개 회전 — 80줄짜리 최소 예제 |
| **공장 라인** <small>예제</small> | 절차적 3D 설비 10대, 바인딩표, 관계 흐름선 — 참조 예제 |

![Hello Twin 예제](assets/img/twin-dev-hello.png)
*Hello Twin — 상자 색이 기기 상태입니다. 2번 상자 위의 날개가 '팬 RPM' 값으로 돕니다.*

트윈 머리의 칩 세 개(**온라인 · 알람 · 데이터**)는 모든 트윈에 공통입니다. **데이터** 는 마지막 스냅샷 이후 시간이며, 3초를 넘으면 `끊김` 으로 바뀌고 트윈의 값은 회색·정지로 보입니다.
고른 보기는 데이터셋마다 기억됩니다.

## 3단계 — 내 첫 트윈 만들기 (10분)

`frontend/src/twins/my-first-twin/index.ts` 파일을 새로 만들고 아래 내용을 붙여 넣습니다.

```ts
import * as THREE from 'three'
import type { TwinModule } from '../types'
import { TWIN_COLORS, createStage, deviceState, fmToWorld } from '../runtime'

const myFirstTwin: TwinModule = {
  id: 'my-first-twin',
  title: '내 첫 트윈',
  version: '0.1.0',
  kind: 'telemetry',
  contract: 1,

  mount(ctx) {
    // ① 무대 — 렌더러·카메라·조명·바닥·마우스 조작·크기 추적을 한 번에
    const stage = createStage(ctx.host, { camera: [17, 13, 12], target: [6, 0, -4] })
    const boxes = new Map<number, THREE.Mesh>()

    // ② 스냅샷(300ms)마다 — 처음 보는 기기는 상자를 만들고, 색을 기기 상태로
    const sync = () => {
      const { devices, relations } = ctx.data()
      for (const d of devices) {
        let box = boxes.get(d.id)
        if (!box) {
          box = new THREE.Mesh(new THREE.BoxGeometry(2.4, 1.6, 2.4), new THREE.MeshStandardMaterial())
          box.position.copy(fmToWorld(d.pos_x, d.pos_y, d.pos_z + 0.8))
          box.userData.deviceId = d.id
          stage.scene.add(box)
          stage.label(box, d.name, [0, 1.1, 0])
          boxes.set(d.id, box)
        }
        ;(box.material as THREE.MeshStandardMaterial).color.set(TWIN_COLORS[deviceState(d, relations)])
      }
    }
    sync()
    ctx.onData(sync)

    // ③ 탭을 떠날 때 정리
    return { dispose: () => stage.dispose() }
  },
}

export default myFirstTwin
```

이제 `frontend/src/twins/registry.ts` 의 `TWIN_REGISTRY` 배열 맨 아래에 한 줄을 추가합니다.

```ts
  {
    id: 'my-first-twin',
    title: '내 첫 트윈',
    datasets: ['factory'],
    load: () => import('./my-first-twin'),
  },
```

저장하면 브라우저가 다시 불러옵니다. 보기 막대에 **내 첫 트윈** 이 생기고, `example` 표시가 없는 모듈이므로 factory 데이터셋에서는 이 트윈이 **기본 보기**가 됩니다.

무엇이 일어났는지 정리하면:

- `createStage` — 3D 무대를 `ctx.host`(트윈 영역) 안에 만듭니다. 크기 변화·마우스 조작·자원 해제를 맡습니다.
- `ctx.data()` · `ctx.onData()` — 현재 기기 목록과, 스냅샷이 올 때마다의 알림입니다.
- `fmToWorld` — fieldmon 기기 좌표(Z 가 높이)를 three.js 좌표(Y 가 위)로 바꿉니다.
- `deviceState` · `TWIN_COLORS` — 모든 트윈이 같은 색 규칙(정상 초록 · 경계 주황 · 경보 빨강 · 오프라인 회색)을 씁니다.

## 4단계 — 값으로 움직이기 (5분)

냉각팬(국번 2) 위에 날개를 올리고 **'팬 RPM'** 값으로 돌립니다. 측정값을 각도에 직접 넣는 대신 **바인딩** 으로 선언하면,
값 다듬기·오프라인 시 정지·이름 오타 검사가 자동으로 붙습니다.

맨 위 import 줄을 바꾸고:

```ts
import { TWIN_COLORS, bind, createStage, deviceState, fmToWorld } from '../runtime'
```

`ctx.onData(sync)` 아래에 추가합니다.

```ts
    // ④ 냉각팬(국번 2) 위의 날개 — 노드 이름 'fan.rotor' 를 바인딩표에서 찾는다
    const fan = ctx.device(2)
    const rotor = new THREE.Group()
    rotor.name = 'fan.rotor'
    rotor.add(new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.06, 0.35), new THREE.MeshStandardMaterial({ color: '#e2e8f0' })))
    rotor.position.copy(fmToWorld(fan?.pos_x ?? 4, fan?.pos_y ?? 0, 1.75))
    stage.scene.add(rotor)

    const bindings = bind(ctx, stage.scene, [
      // 회전 속도(rad/s) = 팬 RPM × 0.01  →  880 rpm 이면 8.8 rad/s
      { target: 'fan.rotor', point: [2, '팬 RPM'], effect: { type: 'spin', axis: 'y', gain: 0.01 } },
    ])
    stage.onFrame((dt, t) => bindings.update(dt, t))
```

마지막 `return` 은 바인딩도 정리하도록 바꿉니다.

```ts
    return {
      dispose: () => {
        bindings.dispose()
        stage.dispose()
      },
    }
```

날개가 돌기 시작합니다. 값은 300ms 마다 오지만 회전은 매 프레임 부드럽게 가감속합니다.
효과는 `spin` 외에도 `rotate`(계기 바늘) · `slide`(실린더) · `level`(수위) · `color`(온도) · `lamp` · `alarm` 등이 있습니다 — [19장](19-twin-binding.md#효과-목록).

## 5단계 — 클릭과 선택 연결 (3분)

3D 에서 상자를 누르면 fieldmon 의 **선택 기기** 가 바뀌고, 다른 화면에서 기기를 고르면 트윈이 그 기기로 카메라를 옮기게 합니다.
`return` 위에 클릭 처리를 넣고, 돌려주는 객체에 `focusDevice` · `resetView` 를 더합니다.

```ts
    // ⑤ 상자 클릭 → fieldmon 기기 선택 (빈 곳 = 해제). 상자의 userData.deviceId 를 쓴다
    stage.onClick((hit) => ctx.selectDevice(hit?.deviceId ?? null))

    return {
      dispose: () => {
        bindings.dispose()
        stage.dispose()
      },
      // 라이브 모니터·기기 매퍼 등 다른 화면에서 기기를 고르면 호출된다
      focusDevice(id) {
        const box = id == null ? undefined : boxes.get(id)
        if (box) stage.flyTo(box, 9)
      },
      // 머리의 "시점" 버튼
      resetView: () => stage.resetView(),
    }
```

상자를 누른 뒤 **Live Monitor** 로 가면 같은 기기가 선택되어 있습니다. 반대로 Live Monitor 에서 기기 카드를 누르고 Digital Twin 으로 돌아오면 카메라가 그 기기로 날아갑니다.

![내 첫 트윈](assets/img/twin-dev-quickstart.png)
*완성된 "내 첫 트윈" — 상자 색은 기기 상태, 2번 위 날개는 팬 RPM 으로 회전합니다.*

## 6단계 — 확인하기 (4분)

트윈이 "정직하게" 동작하는지 세 가지를 확인합니다. 실제 프로젝트의 완료 조건과 같습니다.

1. **오프라인** — **Settings** 의 **Data Source** 스위치를 끕니다. 8~10초 뒤 기기가 오프라인이 되면 상자가 회색이 되고 날개가 서서히 멈춥니다. 다시 켜면 돌아옵니다.
2. **이름 오타** — 바인딩의 `'팬 RPM'` 을 `'팬RPM'` 으로 바꿔 저장합니다. 트윈 머리에 빨간 **점검** 칩이 뜨고, 마우스를 올리면 `국번 2 "냉각팬 1호기" 에 포인트 "팬RPM" 없음` 이 보입니다. 되돌려 놓습니다.
3. **빌드** — 타입 검사와 배포 빌드가 통과하고, 트윈이 별도 파일(청크)로 나뉘는지 봅니다.

    ```bash
    cd frontend
    npx tsc -b
    npm run build        # dist/assets/my-first-twin-*.js 가 따로 생겨야 한다
    ```

## 다음 단계

| 하고 싶은 일 | 읽을 곳 |
|---|---|
| 실제 프로젝트 트윈 시작 | `src/twins/_template` 을 복사 → [18장 규격](18-twin-contract.md) |
| 계기·수위·온도색·램프·배관 흐름 | [19장 바인딩](19-twin-binding.md) · `examples/factory-line/layout.ts` |
| **실제 CAD·파츠리스트로 설비 트윈 만들기** | [17장 설비 트윈 제작 과정](17-twin-process.md) → [20장 CAD·파츠리스트](20-twin-cad.md) |
| 물건 흐름·시퀀스 재현, 가상 시운전 | [21장 설비 동작 모델](21-twin-sim.md) · [22장 트윈 서버](22-twin-server.md) |
| FieldMon 과 PLC 주소 맞추기 | [23장 통신 인터페이스](23-twin-interface.md) |
| AI 에이전트에게 맡기기 | [25장](25-twin-ai-agent.md) |

## 잘 안 될 때

| 증상 | 원인과 해결 |
|---|---|
| 보기 막대가 안 보인다 | 현재 데이터셋이 등록부의 `datasets` 와 다릅니다. **Settings → 데이터셋 프로파일** 이 `factory` 인지 확인하거나, 주소에 `?twin=my-first-twin` 을 붙여 엽니다 |
| "트윈을 열지 못했습니다" | 마운트 중 오류입니다. 패널의 메시지와 브라우저 콘솔(<kbd>F12</kbd>)의 `[twin:my-first-twin]` 줄을 봅니다 |
| 화면이 검다 | 카메라가 엉뚱한 곳을 봅니다. `camera` · `target` 값을 확인하세요. 원격 데스크톱처럼 WebGL 이 없는 환경도 원인이 됩니다 |
| 날개가 안 돈다 | 시뮬레이터가 꺼져 있거나(머리 **데이터** 칩이 `끊김`), 노드 이름(`fan.rotor`)과 바인딩의 `target` 이 다릅니다 |
| 저장해도 바뀌지 않는다 | `registry.ts` 의 `load` 경로(`./my-first-twin`)와 폴더 이름이 같은지 확인합니다 |
