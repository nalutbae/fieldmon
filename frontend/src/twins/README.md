# src/twins — FieldMon 디지털 트윈 모듈

"Digital Twin" 탭에 들어가는 3D 트윈은 모두 이 폴더의 **트윈 모듈**이다.

```
twins/
  types.ts        규격 (TwinModule · TwinContext · TwinHandle · TwinRegistration)
  context.ts      규격 구현 — fieldmon 스토어(WS 스냅샷·선택·토스트)를 감싼다
  TwinHost.tsx    모듈 마운트 + 표준 헤더(온라인·알람·데이터 신선도 칩, 모듈 칩·버튼)
  TwinRouter.tsx  탭 진입점 — 등록된 모듈 ↔ 기본 "기기 배치 뷰" 전환
  registry.ts     등록부  ← 새 트윈은 여기에 한 줄
  runtime/        공통 도구 — createStage · bind · Smoothed/Spinner/Travel · loadModel · CAD 바인딩(cad.ts) · 색 규칙
  _template/      새 모듈 출발점 (복사해서 쓴다)
  examples/
    hello-twin/   Quick Start 예제 (80줄)
    factory-line/ 참조 예제 — 배치표·바인딩표 분리, 관계 흐름선, 오프라인 처리
  AGENTS.md       AI 에이전트 작업 규칙
```

- 빠른 시작: 설명서 **16장** (`docs/content/16-twin-quickstart.md`)
- 설비 트윈 제작 과정: **17장** · 규격: **18장** · 바인딩: **19장** · CAD·파츠리스트 모델: **20장** · 설비 동작 모델: **21장** · 트윈 서버: **22장** · 통신 인터페이스: **23장** · 배포·실설비: **24장** · AI 에이전트: **25장**

예제는 `factory` 데이터셋 + 내장 시뮬레이터로 동작한다 — Digital Twin 탭 위의 보기 막대에서 **Hello Twin** · **공장 라인** 을 누른다.
주소에 `?twin=<id>` 를 붙이면 데이터셋과 관계없이 그 모듈을 연다 (데모·테스트용).
