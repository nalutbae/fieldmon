---
title: 24. 통합 · 배포 · 실제 설비 전환
nav: 24. 배포·실설비 전환
group: 디지털 트윈 제작 (개발자)
description: 빌드와 지연 로드, 외부 3D 앱 임베드, Docker·nginx 설정, 명령 쓰기 추가, 시뮬레이터에서 실제 설비로 전환하는 순서, 출시 점검표
---

# 24. 통합 · 배포 · 실제 설비 전환

## 빌드와 지연 로드

트윈 코드와 모델은 **Digital Twin 탭을 열 때만** 내려받아야 합니다. 등록부의 `load: () => import('./my-plant')` 가 그 경계입니다.

```bash
cd frontend
npx tsc -b && npm run build
```

빌드 결과에서 트윈이 별도 파일로 나뉘었는지 확인합니다.

```
dist/assets/index-*.js          ← 첫 화면 (트윈 코드가 없어야 한다)
dist/assets/TwinRouter-*.js     ← three.js + 기기 배치 뷰
dist/assets/runtime-*.js        ← 트윈 공통 도구
dist/assets/my-plant-*.js       ← 이 트윈
dist/assets/cell-*.glb          ← 모델
```

!!! warning "정적 import 하나가 경계를 무너뜨립니다"
    다른 탭이나 `App.tsx` 에서 트윈 모듈·`runtime` 을 정적으로 import 하면 three.js 가 첫 화면 번들에 들어갑니다.
    트윈 관련 import 는 `src/twins/` 안에서만 합니다.

## 기존 3D 앱을 넣을 때

이미 단독으로 동작하는 3D 앱(예: 가상 시운전 시뮬레이터)이 있다면 다시 만들지 말고 **마운트 가능한 앱** 으로 바꿔 넣습니다.
LINK 분류기 트윈이 이 방법으로 들어갔습니다.

| 할 일 | 내용 |
|---|---|
| 진입점 바꾸기 | `main.ts` 가 하던 일을 `mountApp(host, options) → { dispose }` 로. 단독 실행도 이 함수를 부르게 해 **소스를 하나로** 유지 |
| DOM 범위 | `document.getElementById` 대신 `host.querySelector`. 같은 id 가 두 번 생길 수 있다 |
| CSS 범위 | 모든 선택자를 루트 클래스 아래로 (`.lk-app .panel { … }`). `body` · `:root` 스타일 금지 |
| 크기 | `window.resize` 대신 `ResizeObserver(host)` |
| 해제 | 렌더 루프·리스너·WebSocket·WebGL 을 `dispose()` 에서 모두 정리. 모델 캐시는 재사용 |
| 조작 경로 | 화면 조작을 "명령" 으로 모아 두면(로컬은 바로 적용, 원격은 서버로) 시뮬레이션·원격·섀도가 같은 화면 코드를 쓴다 |

다른 저장소의 소스를 직접 빌드에 포함하려면 Vite 별칭과 three.js 중복 제거를 설정합니다.

```ts
// vite.config.ts
resolve: {
  alias: { '@plant3d': fileURLToPath(new URL('../../plant-3d/src', import.meta.url)) },
  dedupe: ['three'],                         // three 가 두 벌 들어가면 instanceof 검사가 깨진다
},
server: { fs: { allow: [searchForWorkspaceRoot(process.cwd()), '../../plant-3d'] } },
```

```jsonc
// tsconfig.app.json — 외부 소스가 frontend 의 three 타입을 쓰게
"paths": { "@plant3d/*": ["../../plant-3d/src/*"], "three": ["./node_modules/@types/three"] }
```

## Docker 와 nginx

fieldmon 의 프런트 컨테이너(nginx)는 정적 파일과 프록시를 맡습니다. 트윈을 위해 확인할 것:

```nginx
server {
    # Docker 내장 DNS — 컨테이너가 다시 만들어져 IP 가 바뀌어도 요청마다 다시 찾는다
    resolver 127.0.0.11 valid=10s ipv6=off;
    set $fm_backend http://backend:8710;
    set $twin_server http://twin-server:8720;      # 패턴 B 만

    # 해시가 붙은 빌드 파일(트윈 청크·GLB)은 오래 캐시
    location /assets/ { expires 30d; add_header Cache-Control "public, immutable"; }

    location /api/ { proxy_pass $fm_backend; }
    location /ws/  { proxy_pass $fm_backend; proxy_http_version 1.1;
                     proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";
                     proxy_read_timeout 3600s; }
    location /sim/ { proxy_pass $twin_server; proxy_http_version 1.1;           # 패턴 B 만
                     proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";
                     proxy_buffering off; proxy_read_timeout 3600s; }
    location / { try_files $uri $uri/ /index.html; }
}
```

!!! danger "proxy_pass 에 호스트 이름을 직접 쓰면"
    nginx 는 시작할 때 한 번만 IP 를 찾습니다. 백엔드·트윈 서버 컨테이너만 다시 만들면(오버레이 전환, 재배포) 옛 IP 로 보내 **502 Bad Gateway** 가 납니다.
    위처럼 `resolver` + 변수로 두면 프런트를 재시작하지 않아도 따라갑니다.

- 빌드 컨텍스트가 저장소 밖(다른 폴더의 3D 소스)을 포함해야 하면, 상위 폴더를 컨텍스트로 쓰고 `.dockerignore` 를 **화이트리스트**(`*` 후 `!필요한/경로`)로 둡니다. 대용량 자료(CAD 원본·문서)가 빌드에 딸려 가지 않습니다.
- 모델 파일은 이미지에 들어갑니다. 수십 MB 를 넘으면 별도 정적 서버·CDN 을 검토합니다.

## 명령 쓰기 기능 추가

FieldMon 1.0 은 읽기(폴링)만 합니다. 트윈·SCADA 에서 PLC 로 명령을 보내려면 백엔드에 Modbus 쓰기를 추가합니다.
LINK SCADA 에서 추가한 구현을 기준으로 한 요구사항입니다.

| 위치 | 내용 |
|---|---|
| `drivers/modbus.py` | 쓰기 요청 PDU 생성(FC06 단일 · FC16 다중)과 응답 검사 |
| `drivers/modbus_master.py` | **쓰기 대기열** — 폴링 사이에 같은 연결로 보낸다 (동시 접속 수를 늘리지 않음). 성공·실패 카운터 |
| `routes.py` | `POST /api/io/write` `{ "slave", "address", "value" \| "values" }` → `{ ok, raw_hex }`. 시뮬레이터 모드에서는 409 |
| (선택) 프로젝트 API | `POST /api/<프로젝트>/command` `{ "command": "start" }` → 명령 코드로 바꿔 쓰기 |
| 시험 | 가짜 Modbus TCP 서버로 쓰기 → 레지스터 값 확인 (종단 시험) |

트윈 모듈은 `ctx.write()` 만 부르면 됩니다. API 가 없으면 `ctx.write()` 가 안내 오류를 던지므로, 버튼은 그 경우 숨기거나 비활성화합니다.

## 시뮬레이터에서 실제 설비로

트윈은 처음부터 끝까지 같은 화면입니다. 바뀌는 것은 **값을 어디서 받느냐** 뿐입니다.

| 단계 | 패턴 A | 패턴 B | 확인 |
|---|---|---|---|
| 1. 개발 | 내장 시뮬레이터 (데이터셋 파형) | 트윈 서버 sim 모드 | 점검표 전체 |
| 2. 리허설 | Modbus 시뮬레이터/게이트웨이로 실제 프로토콜 폴링 | `plc-test` 오버레이 (에뮬레이터를 PLC 자리에) | 실제와 같은 경로로 16/16 온라인, 명령 왕복 |
| 3. 단독 통신 시험 | Modbus 도구로 PLC 를 직접 읽기 (주소·바이트 순서·하트비트) | 같음 | [11장 현장 장비 연결](11-field-connection.md) |
| 4. 실제 연동 | **Settings → 통신 설정** 을 실제 PLC 로 | `plc` 오버레이 | 값이 현장과 일치, 섀도 불일치 목록이 비어 있음 |
| 5. 운영 | 알람·태그·이력과 함께 | 같음 | [12장 운영](12-operations.md) |

!!! tip "불일치는 기회입니다"
    실제 연동 첫날 트윈과 현장이 다르게 움직이는 곳이 바로 배선·주소·PLC 논리의 오류 후보입니다.
    섀도의 불일치 목록(패턴 B)이나 바인딩 값(패턴 A)을 현장 점검표로 쓰세요.

## 점검표

출시 전에 모두 확인합니다. AI 에이전트에게 맡길 때도 이 표를 완료 조건으로 줍니다 ([25장](25-twin-ai-agent.md)).

**기능**

- [ ] 등록한 데이터셋에서 보기 막대에 트윈이 나오고, 기본 보기 규칙대로 열린다
- [ ] 머리에 빨간 **점검** 칩이 없다 (노드·포인트 이름 모두 맞음)
- [ ] 바인딩한 값이 바뀌면 3D 가 부드럽게 따라간다
- [ ] 3D 클릭 ↔ 라이브 모니터 선택이 양방향으로 맞는다
- [ ] **시점** 버튼이 시작 시점으로 돌아간다

**정직함**

- [ ] 시뮬레이터(또는 통신)를 끄면 10초 안에 회색·정지, 켜면 복귀
- [ ] 브라우저 네트워크를 끊으면 **데이터** 칩이 `끊김`, 트윈이 정지
- [ ] 추정·시뮬레이션으로 그린 요소가 구분되어 보인다
- [ ] 라벨 값에 단위가 있고, 알람 상태가 색으로 드러난다

**안정성·성능**

- [ ] 보기 전환을 10번 반복해도 콘솔에 오류·WebGL 컨텍스트 경고가 없고, 메모리가 계속 늘지 않는다
- [ ] 백엔드(·트윈 서버)를 재시작해도 새로고침 없이 복구된다
- [ ] 대상 PC(관제실 PC·원격 화면)에서 30fps 이상, 첫 표시 3초 이하
- [ ] `npm run build` 에서 트윈이 별도 청크

**보안·운영**

- [ ] 사용자 입력이 라벨 HTML 에 들어갈 때 `escapeHtml` 을 거친다
- [ ] 명령 버튼은 확인 창이 있고, PLC 인터록을 문서로 확인했다
- [ ] 모델 파일에 기밀 형상이 남아 있지 않다
- [ ] 트윈 폴더에 README (무엇을 보여 주는지, 바인딩표 검토자·날짜) 가 있다

## 성능 재기

- `stage.stats()` 가 `{ fps, calls, triangles }` 를 돌려줍니다. 개발 중에는 모듈에서 `if (import.meta.env.DEV) Object.assign(window, { __stage: stage })` 로 잠시 노출해 콘솔에서 `__stage.stats()` 를 봅니다.
- 브라우저 성능 도구(<kbd>F12</kbd> → Performance)로 프레임 시간과 가비지 수집을 봅니다.
- **헤드리스 캡처는 성능 측정이 아닙니다.** GPU 없는 자동 시험(SwiftShader)은 1fps 미만이 흔합니다. 기능 확인에만 쓰고, 성능은 실제 PC 에서 잽니다.

## 유지보수

| 바뀌는 것 | 트윈에 생기는 일 | 대응 |
|---|---|---|
| 포인트 이름 변경 | 머리에 **점검** 칩, 해당 움직임 정지 | 바인딩표 수정 (이름이 약속이므로 변경은 공지) |
| 기기 추가 | 배치표에 없으면 트윈에 안 보임 | 배치표에 추가, 모델 배치 |
| 알람 범위 변경 | 상태색·`alarm` 효과는 자동 반영 | `input` 범위를 쓴 효과는 함께 검토 |
| CAD 설계 변경 | 모델 불일치 | 변환 스크립트로 GLB 재생성, 노드 이름 유지 확인 |
| 규격 버전 변경 | 콘솔 경고 | [18장 버전 정책](18-twin-contract.md#버전-정책)대로 이전 |
