# fieldmon 디지털 트윈 키트

fieldmon 의 **Digital Twin** 메뉴에 설비 전용 3D 트윈을 넣는 표준입니다. 아래가 들어 있습니다.

- **설명서**: 개발자용 8개 장(15~22장). 빠른 시작, 규격, 바인딩, 모델, 트윈 서버, 배포, AI 에이전트 가이드를 다룹니다.
- **프레임워크**: 모듈 규격, 보기 전환, 공통 런타임.
- **예제 2개**: Hello Twin, 공장 라인.
- **새 모듈 템플릿**과 **AI 에이전트 규칙**.
- **자동 점검 스크립트**.

이 폴더는 **fieldmon 저장소와 같은 구조**입니다. 그대로 fieldmon 최상위에 덮어 복사하면 됩니다.

## 적용 방법

```bash
# 1) 복사 — fieldmon 저장소 최상위에서
cp -r <이 폴더>/frontend <이 폴더>/docs  .
```

```diff
# 2) frontend/src/App.tsx 한 줄 — Digital Twin 탭의 진입점을 TwinRouter 로
-const TwinTab = lazy(() => import('./tabs/TwinTab').then((m) => ({ default: m.TwinTab })))
+const TwinTab = lazy(() => import('./twins/TwinRouter').then((m) => ({ default: m.TwinRouter })))
```

```bash
# 3) 확인
cd frontend && npx tsc -b && npx oxlint src/twins && npm run build
cd .. && docs/.venv/bin/python docs/build.py            # 설명서 사이트 다시 만들기 (PDF 는 --pdf)
```

브라우저에서 factory 데이터셋(내장 시뮬레이터)을 연 뒤 **Digital Twin** 탭으로 갑니다. 위쪽 **보기** 막대에 **Hello Twin**, **공장 라인** 예제가 나오면 적용된 것입니다.

## 파일

| 구분 | 경로 | 내용 |
|---|---|---|
| 새 파일 | `frontend/src/twins/types.ts` | 트윈 모듈 규격 v1: TwinRegistration, TwinModule, TwinContext, TwinHandle |
| | `frontend/src/twins/context.ts` | 규격 구현. fieldmon 스토어(WS 스냅샷, 선택, 토스트)를 감쌉니다 |
| | `frontend/src/twins/TwinRouter.tsx` · `TwinHost.tsx` | 탭 진입점(보기 전환)과 모듈 마운트. 표준 머리에 온라인·알람·데이터·점검 칩이 붙습니다 |
| | `frontend/src/twins/registry.ts` | 등록부. 예제 2개가 들어 있고, 새 트윈은 여기에 한 줄 추가합니다 |
| | `frontend/src/twins/runtime/` | 공통 도구: `createStage`, `bind`(선언형 바인딩), `Smoothed`·`Spinner`·`Travel`, `loadModel`, 색 규칙 |
| | `frontend/src/twins/examples/hello-twin/` | Quick Start 예제 (80줄) |
| | `frontend/src/twins/examples/factory-line/` | 참조 예제: 절차적 설비 10대, 배치표·바인딩표, 관계 흐름선, 오프라인 처리 |
| | `frontend/src/twins/_template/` | 새 모듈 출발점 |
| | `frontend/src/twins/AGENTS.md` · `README.md` | AI 에이전트 작업 규칙, 폴더 안내 |
| | `frontend/scripts/twin_check.py` | 자동 점검: 마운트, 점검 칩, 전환 반복, 오프라인, 콘솔 오류. 실패하면 종료 코드 1 |
| | `docs/content/15-twin-dev.md` ~ `22-twin-ai-agent.md` | 설명서 「디지털 트윈 제작 (개발자)」 8개 장 |
| | `docs/assets/diagrams/twin-*.svg` · `docs/assets/img/twin-dev-*.png` | 그림 |
| 수정 | `docs/content/00-index.md` | 첫 화면에 카드 하나와 구성표 한 줄 추가 |
| | `docs/content/09-twin.md` | 「전용 트윈 보기」 절 추가 |
| 한 줄 수정 | `frontend/src/App.tsx` | 위 2) (이 폴더에는 들어 있지 않습니다) |

- 백엔드는 바꾸지 않았고 npm 의존성도 추가하지 않았습니다. three.js와 그 addons만 씁니다.
- 기존 「기기 배치 뷰」(`tabs/TwinTab.tsx`)는 그대로입니다. 맞는 트윈이 없는 데이터셋에서는 지금과 똑같이 보입니다.
- 예제는 `example: true` 라서 자동으로 열리지 않습니다. factory 데이터셋에서는 기본 보기가 여전히 기기 배치 뷰이고, 그 위에 보기 막대만 생깁니다. `docs/tools/capture.py` 로 다시 찍으면 `twin.png` 위쪽에 이 막대가 함께 찍힙니다.

## 검증한 것 (2026-11-29)

fieldmon `main` 커밋 `ed087e4`(사용자 설명서 추가)를 깨끗하게 클론한 뒤, 이 키트를 적용하고 확인했습니다.

| 항목 | 결과 |
|---|---|
| 타입 검사 `tsc -b` (TypeScript 7.0.2), `oxlint src/twins` | 오류 0, 경고 0 |
| `vite build` (Vite 8.3.8) | 통과. hello-twin 1.3 KB · factory-line 16 KB · runtime 15 KB 가 별도 청크로 나뉨 (첫 화면 번들 변화 없음) |
| 백엔드 (빈 데이터 폴더, factory 데이터셋, 시뮬레이터) + `vite preview` + Chrome | 보기 막대, 예제 2개, 기기 배치 뷰 복귀 정상 |
| `twin_check.py factory-line --offline --switch 5` | 7/7 통과: 오프라인 라벨 10/10, 전환 후 캔버스 1개, 콘솔 오류 0 |
| Quick Start(16장) 코드 블록을 **문서 그대로 조립**한 `my-first-twin` | 빌드·`twin_check` 7/7. 오타 시험에서 문서에 적힌 메시지와 똑같은 점검 칩이 나옴 |
| 선택 동기화 | Live Monitor에서 보일러를 고르면 트윈에 청록 테두리가 생기고 카메라가 그쪽으로 이동 |
| 설명서 빌드 (`docs/build.py`) | 23쪽. 링크·앵커·그림 검사에서 깨진 곳 0. 밝은/어두운 테마 모두 확인 |

확인하지 못한 것:

- **실제 GPU에서의 프레임 수.** 검증은 GPU가 없는 헤드리스 Chrome(SwiftShader)에서 했습니다.
- **PDF 빌드** (`build.py --pdf`). 실행하지 않았습니다.
- **트윈 서버 패턴(20장).** 키트에 실행 예제가 없습니다. LINK 분류기 프로젝트(`3d-simulator-scada`) 경험을 일반화한 설명입니다.
