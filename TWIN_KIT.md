# fieldmon 디지털 트윈 키트 (v2 · 2026-12-01)

fieldmon 의 **Digital Twin** 메뉴에 들어갈 설비 트윈을 만드는 표준입니다.
대상은 기본 트윈(상태 표시)부터, 실제 CAD·파츠리스트·PLC 논리로 움직이고 FieldMon 과 통신 인터페이스를 맞춘 **설비 트윈**까지입니다.

> 이 파일(`TWIN_KIT.md`)은 키트 안내서입니다. **fieldmon 에 복사하지 마세요** — 복사할 것은 `frontend/`, `docs/`, `tools/` 세 폴더뿐입니다.

## 구성

| 폴더 | 내용 |
|---|---|
| `docs/content/15~25` | 설명서 「디지털 트윈 제작 (개발자)」 11개 장 + `00-index.md`·`09-twin.md` 수정본 |
| `docs/assets/` | 그림 (`twin-*.svg` 4개, `twin-dev-*.png` 6장) |
| `frontend/src/twins/` | 트윈 모듈 프레임워크 — 규격·보기 전환·런타임(`runtime/cad.ts` 포함)·템플릿·예제 2개·`AGENTS.md` |
| `frontend/scripts/twin_check.py` | 트윈 화면 자동 점검 |
| `tools/twin-cad/` | STEP → GLB + 노드 대장, 파츠리스트(xlsx) 추출, CAD ↔ BOM 대조표 |
| `tools/twin-interface/` | 레지스터 맵 점검 · PLC 주소표 · FieldMon 데이터셋 생성 · 등록 · 값 대조 검증 |

설명서 장 구성:

| 장 | 내용 |
|---|---|
| 15 개요 | 기본 트윈과 설비 트윈, 두 가지 구조, 읽는 순서, 핵심 원칙 |
| 16 Quick Start | 30분 — 예제 보기, 모듈 만들기, 값 바인딩, 선택 연결 |
| **17 설비 트윈 제작 과정** | CAD 에서 운영까지의 지도 — 입력 자료, 단일 원본 표, 단계와 통과 조건, 권장 구조, LINK 사례 |
| 18 모듈 규격 · 19 바인딩 | API, 바인딩 효과, 값 다듬기, 정직한 표시 |
| **20 CAD·파츠리스트로 3D 모델** | STEP → GLB, 노드 대장, BOM 대조, **장치 대장**, 재질 규칙·이동부·센서 표시, 배치 측정과 추정 관리 |
| **21 설비 동작 모델** | 스캔 구조, PLC 런타임, 래더 이식 규칙·제안 프로그램, 플랜트 모델, 배치↔PLC 정합성, 회귀 시나리오 |
| 22 트윈 서버 | sim·plc 모드, 스냅샷 프로토콜, `mountApp` 어댑터 |
| **23 통신 인터페이스** | 레지스터 맵 하나로 FieldMon·트윈 서버·PLC·화면 맞추기, `regmap.py` 검증 |
| 24 배포·실설비 전환 · 25 AI 에이전트 | 점검표 · 플레이북 A(기본)·**B(CAD 기반 설비 트윈)** |

## fieldmon 에 적용

### 이미 v1(11-29)을 넣은 fieldmon 이라면

v1 에서 장 번호가 바뀌었으므로, 옛 장 파일을 먼저 지우고 복사합니다. 지우지 않으면 옛 장이 사이트에 같이 생깁니다.

```bash
cd <fieldmon>
git checkout -- README.md      # v1 을 폴더째 복사하면서 덮어쓴 fieldmon 의 README.md 복구
rm docs/content/17-twin-contract.md docs/content/18-twin-binding.md docs/content/19-twin-assets.md \
   docs/content/20-twin-server.md docs/content/21-twin-deploy.md docs/content/22-twin-ai-agent.md
cp -r <키트>/frontend <키트>/docs <키트>/tools .
```

### 처음 넣는다면

```bash
cd <fieldmon>
cp -r <키트>/frontend <키트>/docs <키트>/tools .
```

### 공통 — App.tsx 한 줄과 확인

```diff
# frontend/src/App.tsx — Digital Twin 탭의 진입점을 TwinRouter 로
-const TwinTab = lazy(() => import('./tabs/TwinTab').then((m) => ({ default: m.TwinTab })))
+const TwinTab = lazy(() => import('./twins/TwinRouter').then((m) => ({ default: m.TwinRouter })))
```

```bash
cd frontend && npx tsc -b && npx oxlint src/twins && npm run build
cd .. && docs/.venv/bin/python docs/build.py              # 설명서 사이트 다시 만들기 (PDF 는 --pdf)
cd tools/twin-cad && npm install                          # CAD 도구를 쓸 때 (FreeCAD 1.1 콘솔 필요)
```

- `tools/twin-cad/.gitignore` 가 `node_modules/` · `.cad-cache/`(FreeCAD 메시 덤프 캐시) · `work/` 를 제외합니다. 변환 결과 GLB 와 노드 대장은 커밋합니다.
- 백엔드는 바꾸지 않습니다. 새 데이터셋은 `regmap.py dataset` 으로 만든 파일을 `backend/app/datasets/` 에 넣고 `__init__.py` 에 등록합니다 (23장).

## v1 → v2 바뀐 점

| 구분 | 내용 |
|---|---|
| 새 장 | 17 설비 트윈 제작 과정 · 21 설비 동작 모델 · 23 통신 인터페이스 |
| 다시 쓴 장 | 15 개요(기본 트윈 ↔ 설비 트윈) · 20 CAD·파츠리스트로 3D 모델(옛 19 「3D 모델과 에셋」) · 25 AI 에이전트(플레이북 B) · 22 트윈 서버(어댑터 코드) |
| 장 번호 | 17→18 규격 · 18→19 바인딩 · 19→20 모델 · 20→22 서버 · 21→24 배포 · 22→25 AI |
| 새 코드 | `frontend/src/twins/runtime/cad.ts` (`cadSpace` · `applyMaterials` · `mover` · `rotor` · `beam` · `indicator` · `cadBounds`) |
| 새 도구 | `tools/twin-cad/` · `tools/twin-interface/` |
| 수정 | `AGENTS.md`(설비 트윈 절), `runtime/index.ts`(cad 내보내기), 주석의 장 번호 |

## 검증한 것

fieldmon `ed087e4` 깨끗한 클론에 키트를 적용해 확인했습니다 (2026-11-29 ~ 12-01).

| 항목 | 결과 |
|---|---|
| `tsc -b` · `oxlint src/twins` · `vite build` | 오류 0 · 경고 0 · 트윈 모듈·런타임이 별도 청크 |
| 예제 · Quick Start(문서 코드 블록 그대로 조립) | `twin_check.py` 전부 통과, 오타 시험에서 문서와 같은 점검 메시지 |
| `build_glb.mjs` — 실제 STEP(컨베이어 분류기 72 MB) | FreeCAD 65초 · 노드 266 · 삼각형 76만 → 36만 · GLB 2.84 MB. 노드 대장 바운딩이 기존 수작업 측정값과 일치 (벨트 339~1021·Z71, 스토퍼 면 587.5 …) |
| `partslist.py` | 1차 분류기 BOM 41품목 · LINK BOM 69품목 — 원본 품목 수와 일치 (합계 행 제외, 병합 셀 표시) |
| `match_parts.py` | 일치 8 · 유사 8 · 없음 25. 팀이 손으로 찾았던 대체 모델(BYD30↔BYD50, KAW101↔KAW201, 매니폴드 KS210)을 그대로 찾음 |
| `runtime/cad.ts` — 위 GLB 를 FieldMon 트윈으로 | 바로 선 형상, 재질 규칙, 이동부·광축·벨트 이송 동작. 브라우저에서 잰 BLOCK_002 바운딩(588~618 mm)이 노드 대장과 일치 |
| `regmap.py check / doc / dataset` | 예제 맵·LINK 맵 통과. 생성한 데이터셋이 fieldmon 데이터셋 검증기를 통과 (LINK 16기기·178포인트) |
| `regmap.py apply / verify` | 빈 fieldmon 에 LINK 맵 등록 2.5초 → link-sim 폴링 16/16 → 구성 일치 · 값 178/178. 일부러 틀린 맵(주소 1 차이·배율 누락)은 구성 2건·값 8건으로 정확히 잡음 |
| 설명서 빌드 | 링크·앵커·그림 검사 통과 (빌드 결과는 아래 확인 참고) |

확인하지 못한 것:

- 실제 GPU 에서의 프레임 수 — 검증은 헤드리스 Chrome(SwiftShader).
- 실제 PLC — 값 대조는 sim 모드 트윈 서버(link-sim)를 PLC 대신 썼습니다.
- PDF 빌드 (`build.py --pdf`).
- FreeCAD 가 Windows 이외 환경에서 `freecadcmd` 로 도는지.
