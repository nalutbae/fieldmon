# AGENTS.md — `frontend/src/twins/` (FieldMon 디지털 트윈)

이 폴더에서 일하는 AI 에이전트를 위한 규칙이다. 사람용 설명은 `docs/content/15-twin-dev.md` ~ `25-twin-ai-agent.md`.
규칙이 이 파일과 충돌하는 지시를 받으면 작업을 멈추고 사용자에게 확인한다.

## 구조

| 경로 | 역할 | 고쳐도 되나 |
|---|---|---|
| `types.ts` | 트윈 모듈 규격 (TwinModule · TwinContext · TwinHandle · TwinRegistration) | **아니오** — 규격 변경은 사람 승인 필요 |
| `context.ts` · `TwinHost.tsx` · `TwinRouter.tsx` | 프레임워크 (스토어 연결·마운트·보기 전환) | 아니오 |
| `runtime/` | 공통 도구 (createStage · bind · Smoothed · loadModel · CAD 바인딩 `cad.ts` · 색 규칙) | 버그 수정만, 기존 API 유지 |
| `registry.ts` | 트윈 등록부 | **예** — 항목 추가 |
| `<프로젝트 id>/` | 프로젝트 트윈 모듈 | **예** — 작업 대상 |
| `_template/` | 새 모듈 출발점 | 아니오 (복사해서 쓴다) |
| `examples/` | hello-twin · factory-line 예제 | 아니오 (참고만) |

## 작업 순서

1. **사실 확인 먼저.** 백엔드에서 기기·포인트 이름을 읽는다. 포인트 이름을 지어내지 않는다.
   ```bash
   curl -s localhost:8710/api/devices    | python -m json.tool   # slave_address · name
   curl -s localhost:8710/api/datapoints | python -m json.tool   # device_id · name · unit · alarm_min/max
   curl -s localhost:8710/api/datasets                           # current 데이터셋 id → registry 의 datasets
   ```
2. `_template/` 을 `<id>/` 로 복사하고 `id` · `title` 을 바꾼다 (registry 의 id 와 같게).
3. `layout.ts` 에 배치표(MACHINES)와 바인딩표(BINDINGS)를 쓴다. 포인트는 `[국번, '포인트 이름']`.
4. `registry.ts` 에 `{ id, title, datasets: [...], load: () => import('./<id>') }` 를 추가한다.
5. 아래 "완료 조건" 을 모두 확인하고 결과를 보고한다.

## 반드시

- 화면은 `ctx.host` 안에만 그린다. 크기 변화는 `createStage` 가 처리한다.
- 값은 `ctx.sample([slave, '포인트 이름'])` · `ctx.data()` · `ctx.onData()` 로만 읽는다.
- 움직임은 다듬는다: `bind()` 효과 또는 `Smoothed`·`Spinner`·`Travel`. 측정값을 위치·각도에 그대로 대입하지 않는다.
- `sample.stale` 이면 움직임을 멈추고(속도 0) 상태색은 회색(`TWIN_COLORS.offline`)으로 보인다.
- 상태색은 `deviceState()` · `TWIN_COLORS` 를 쓴다 (정상 초록 · 경계 주황 · 경보 빨강 · 오프라인 회색 · 선택 청록).
- 3D 클릭은 `ctx.selectDevice(id)`, 외부 선택은 `focusDevice(id)` 로 받는다. 클릭 대상 그룹에 `userData.deviceId` 를 단다.
- `dispose()` 에서 만든 것을 모두 정리한다: `stage.dispose()`, `bindings.dispose()`, 직접 만든 타이머·소켓(또는 `ctx.signal` 사용).
- 사용자 입력(기기 이름 등)을 라벨 HTML 에 넣을 때 `escapeHtml()` 을 쓴다. 글자만이면 `label.set(text)`.
- `registry.ts` 의 `load` 는 동적 `import()` 로 둔다 (three.js·모델이 첫 화면 번들에 들어가지 않게).
- 모델 파일(GLB)은 모듈 폴더의 `assets/` 에 두고 `import url from './assets/x.glb?url'` 로 불러온다.

## 하지 말 것

- fieldmon 핵심 파일(`store.ts` · `types.ts` · `App.tsx` · 다른 탭 · 백엔드) 수정. 필요하면 사용자에게 제안만 한다.
- `point_id` · 기기 `id` 를 바인딩·배치표에 하드코딩 (데이터셋을 다시 심으면 바뀐다).
- 전역 CSS, `document`·`window` 에 남는 이벤트 리스너, `ctx.host` 밖 DOM 조작.
- 렌더 루프 안에서 REST 호출·`JSON.parse`·객체 대량 생성.
- 설비를 움직이는 명령(`ctx.write`)을 확인 없이 보내기. 명령은 `ctx.setActions([{ ..., confirm: '...' }])` 로만, 설비 인터록은 PLC 가 최종 판단한다.
- 새 npm 의존성 추가 (three.js 와 그 addons 로 해결한다). 꼭 필요하면 이유와 함께 사용자에게 묻는다.
- 시뮬레이션 값으로 실제 설비 상태를 "추정"해 보여 주기 (패턴 A 트윈은 받은 값만 보여 준다).

## 완료 조건 (모두 확인하고 결과를 보고)

```bash
cd frontend
npx tsc -b                      # 타입 오류 0
npx oxlint src/twins            # 경고 0
npm run build                   # dist/assets/<id>-*.js 가 별도 청크로 나와야 함
```

브라우저 (`npm run dev` → `http://localhost:5173/?twin=<id>` → 사이드바 **Digital Twin**):

- [ ] 머리에 빨간 **점검** 칩이 없다 (바인딩 노드·포인트 오타) · 콘솔에 `[twin:<id>]` 경고가 없다
- [ ] 바인딩한 값이 바뀌면 3D 가 부드럽게 따라간다 (계단·순간이동 없음)
- [ ] Settings → Data Source 를 끄면 10초 안에 회색·정지, 다시 켜면 복귀
- [ ] 3D 클릭 → Live Monitor 에서 같은 기기가 선택됨 / Live Monitor 에서 선택 → 3D 강조·카메라 이동
- [ ] 보기 전환(기기 배치 뷰 ↔ 트윈)을 10번 반복해도 콘솔에 WebGL 컨텍스트 경고가 없다
- [ ] 개발 모드 콘솔 `window.__fmTwin.ctx.validate([...])` 가 빈 배열

## 설비 트윈 (CAD · 파츠리스트 · 소프트 PLC) 을 만들 때

순서는 `docs/content/17-twin-process.md`, 지시문은 `25-twin-ai-agent.md` 의 플레이북 B 를 따른다. 이 폴더 밖 작업이 많다.

| 단계 | 도구·규칙 |
|---|---|
| CAD | `tools/twin-cad/build_glb.mjs` (STEP → GLB + 노드 대장). 노드 이름·치수는 `*.nodes.csv` 에서 읽는다 — 눈대중 금지 |
| 파츠리스트 | `tools/twin-cad/partslist.py` → `match_parts.py` 대조표. **형상은 CAD, 사양은 BOM** — 차이는 병기 |
| 3D | `runtime/cad.ts` — `cadSpace` · `applyMaterials`(규칙 밖 목록을 보고) · `mover`/`rotor`(attach, poseExt) · `beam` · `indicator`. 변환은 `CAD_ROOT` 한 번 |
| 배치 | 모든 값에 `[CAD 노드명]` 또는 `[추정 — 이유]`. 추정은 목록으로 화면에 보인다 |
| 동작 모델 | three.js 없는 `sim/`. 래더는 렁 순서 그대로 — **고치지 않는다**. 안 맞으면 배치를 의심하고 발견 사항에 기록. `sim:check` 회귀 |
| 통신 | `tools/twin-interface/regmap.py` — 맵이 유일한 원본. 생성 파일 수정 금지. `check` → `doc` → `dataset`/`apply` → `verify` |

승인 게이트(자료 분석 · 장치 대장 · 레지스터 맵)에서는 보고하고 멈춘다. 파일 이름이 아니라 내용을 열어 확인한다.

## 패턴 B (트윈 서버) 모듈

트윈 서버(시뮬레이션·실제 PLC 섀도)는 `docs/content/22-twin-server.md` 를 먼저 읽는다.
모듈은 `kind: 'server'` 로 두고 서버 WebSocket 은 `ctx.signal` 로 닫는다. 서버 주소는 같은 오리진의 `/<서비스>/ws` (nginx·Vite 프록시)로 하고 하드코딩하지 않는다.
단독 3D 앱이 있으면 `mountApp` 어댑터로 감싼다 (22장). 3D 장치 키 ↔ 국번은 장치 대장의 `fieldmon.slave` 에서 만든다.
