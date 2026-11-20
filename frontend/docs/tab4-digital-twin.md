# Tab 4 — Digital Twin Workspace (three.js)

산업 설비 10대를 20×20 격자 바닥에 배치하고, WS 스냅샷(0.3s)의 상태·알람·활성 관계를
3D 로 시각화하는 화면. **vanilla three.js(r187)** 를 React 19 에 얹은 구조다.

```
src/
  tabs/TwinTab.tsx                      # 레이아웃 · 선택 패널 · 범례 (React)
  components/three/
    DigitalTwinCanvas.tsx               # props → 씬 명령 래퍼 (React 경계)
    twinScene.ts                        # TwinScene: 씬/렌더루프/자원 소유자 (vanilla)
    twinColors.ts                       # 상태→색상, 좌표 매핑, 라벨 텍스트 (순수 함수)
```

## 컴포넌트 계약

```ts
<DigitalTwinCanvas
  devices={devices}                     // Device[]  (WS 스냅샷 그대로)
  latestValues={latestValues}           // Map<deviceId, DataPointValue[]>
  activeRelations={activeRelations}     // Relation[] (active_relations)
  onSelectDevice={(id) => ...}          // 박스 클릭 = 기기 id, 빈 공간 클릭 = null
  selectedDeviceId={selectedDeviceId}
  bloom={bloom} autoRotate={autoRotate}
  resetSignal={n}                       // 증가하면 카메라 시점 복귀
/>
```

`DigitalTwinCanvas` 는 **props 만 받는다.** 씬 내부 구조를 모르므로, 이후 GLTF 모델로
교체할 때는 `TwinScene.createDeviceNode()` 안에서 박스를 GLTF 로 바꾸고
`update()` 의 위치/색 갱신 경로만 유지하면 된다(공개 props 는 그대로).

## 상태 → 색상 규칙 (`resolveStatus`)

| 조건 | 상태 | 본체 emissive |
| --- | --- | --- |
| 포인트 알람 0 | `normal` | `#34d399` |
| 포인트 알람 1 | `warning` | `#f59e0b` |
| 알람 2+ **또는** 활성 관계에 포함 | `critical` | `#ef4444` + 3.3Hz pulse |
| 오프라인(8s 무수신) | — | 회색으로 감쇠, 발광 최소 |

색은 매 프레임 `Color.lerp`(지수 감쇠, `k = 1 - e^(-7dt)`)로 전환한다 — 상태가
바뀔 때 깜빡이지 않고 부드럽게 물든다. 발광은 항상 켜져 있어(은은한 glow) bloom 이
꺼진 저사양 모드에서도 상태를 읽을 수 있다.

## 좌표 매핑

백엔드 시드는 `pos_x ∈ [0,12]`, `pos_y ∈ [0,8]`, `pos_z = 0`(높이) 이므로
월드 좌표는 `x = pos_x - 6`, `z = pos_y - 4`, `y = pos_z` 로 평행이동한다(20×20 격자 중앙).
격자: `GridHelper(20, 20)` + 4m 굵은 격자 + `AxesHelper(2.4)`.

## 관계 흐름선

`active_relations` 가 1건 이상이면 source→target 사이에 2차 베지어 아치를 만든다.

- 본체: `TubeGeometry(curve, 48, 0.05)` — `rel.color` 를 그대로 사용
- 광휘: 반경 0.16 튜브(Additive, opacity ≈ 0.12) — 네온 배관 느낌
- 파티클: 커브 위 6개의 점이 `t` 를 0→1 로 흐르며 방향을 보여준다 (`PARTICLE_SPEED = 0.28/s`)

관계는 임계값 근처에서 스냅샷마다 켜졌다 꺼질 수 있어, 비활성 시 **1.2s 페이드아웃**
후 숨긴다. 지오메트리는 LRU 로 30s 보관 후 해제(최대 24개) — 재활성화 시 재사용.

## 성능 설계

- **메시 재생성 금지**: `update()` 는 `Map<deviceId, DeviceNode>` diff 로 위치/색/라벨만
  갱신한다. 계측 결과 스냅샷 2초 경과 후에도 mesh/geometry UUID 동일, 좌표 변경 시에도 동일 인스턴스.
- **라벨은 HTML 오버레이**: 스프라이트 텍스처 대신 절대배치 div 를 프레임마다
  `translate3d` 로 투영. 화면 픽셀 크기가 고정이라 원거리에서도 판독 가능하고,
  텍스트는 값이 바뀔 때만(350ms 스로틀) DOM 을 건드린다.
- **Bloom 은 선택적**: `EffectComposer + UnrealBloomPass(0.4, 0.34, 0.42) + OutputPass`.
  토글 시 컴포저를 지연 생성/해제하며, `saveData` 또는 모바일(coarse pointer·4코어 이하)
  에서는 기본 OFF, 그림자·DPR 도 함께 낮춘다.
- **자동 강등**: 0.5s 창 FPS < 42 가 4회 연속이면 DPR 1 → Bloom OFF 로 한 단계 내린다(HUD 에 `AUTO`).
- **백그라운드 탭**: rAF 루프는 프레임을 건너뛰지만, 데이터 갱신 시 1프레임만 그려
  탭을 다시 열었을 때 빈 캔버스가 보이지 않게 한다.
- **코드 스플리팅**: `TwinTab` 은 `React.lazy` — three.js(≈646KB, gzip 161KB)는 Tab 4 를
  처음 열 때만 내려받는다. 초기 번들은 251KB(gzip 79.7KB).
- **자원 해제**: `TwinScene.dispose()` 가 지오메트리·머티리얼·텍스처·렌더타겟·OrbitControls
  리스너를 정리하고 `forceContextLoss()` 로 WebGL 컨텍스트를 반납한다. 탭 전환 계측에서
  `disposed=true`, canvas 0개, 컨텍스트 재생성 정상 확인.

## 조작

- 드래그: 오빗 회전 · 휠: 줌 · 우클릭 드래그: 팬 (OrbitControls, polar 0.16~0.485π 제한)
- 클릭(드래그 6px 미만): 기기 선택 → 우측 패널에 포인트 상세 / 빈 곳 클릭 시 선택 해제
- 헤더 버튼: 자동 회전 · Bloom · 시점 초기화(0.55s 이징)

## 개발용 계측 훅

`import.meta.env.DEV` 에서만 `window.__FIELDMON_TWIN__` 이 노출된다.

```js
window.__FIELDMON_TWIN__.state()
// { deviceCount, relationCount, selectedId, bloom, fps, drawCalls, triangles,
//   devices: [{ id, name, status, color, online, alarms, screen: {x,y} }] }
```

`screen` 은 캔버스 기준 CSS 픽셀 좌표라 E2E 에서 실제 클릭 좌표로 그대로 쓸 수 있다.

## 검증 기록

- `npm run build` — PASS (`tsc -b && vite build`, 2160 modules)
- `npm run lint` — PASS (oxlint, 0 warnings / 0 errors)
- 브라우저 실측 — 60 FPS, 102 draw calls, 7.3k triangles (1500×900, DPR 2)
- 실시간 반영 — 기기 2번 상태 `normal(#34d399)` ↔ `critical(#ef4444)` 전이, 라벨 값 871→985→1015 rpm
- 메시 불변 — 2초 경과·좌표 변경 후에도 mesh/geometry UUID 동일
- 흐름 애니메이션 — 활성 링크 8회 샘플에서 파티클 좌표 8종(이동 확인)
- 클릭 선택/해제 — `selectedId: 1 → null` (빈 바닥 클릭), 우측 패널 포인트 리스트 표시
- 언마운트 — 탭 이탈 시 `disposed=true`, canvas 0, `__FIELDMON_TWIN__` 삭제, 재진입 시 재생성·60 FPS
- 콘솔 에러 0건 (error/unhandledrejection/console.error 후킹)
