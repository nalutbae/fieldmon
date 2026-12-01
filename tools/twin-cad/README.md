# tools/twin-cad — CAD·파츠리스트로 트윈 모델 만들기

설명서 **20장**의 도구입니다. 사용자의 실제 CAD(STEP)와 파츠리스트(엑셀)에서 웹 트윈용 모델과 대조표를 만듭니다.

| 도구 | 입력 | 결과 |
|---|---|---|
| `build_glb.mjs` | STEP (어셈블리) | `*.glb` (meshopt 압축, mm·Z-up → m·Y-up 루트), `*.nodes.csv` (노드 대장: 이름·three.js 이름·삼각형·CAD mm 바운딩), `*.tree.txt` |
| `step_to_mesh.py` | (build_glb 가 FreeCAD 콘솔로 실행) | 메시 덤프 캐시 `cad.json` + `cad.bin` |
| `partslist.py` | 파츠리스트 `.xlsx` | `parts.json` · `parts.csv` (머리글 자동 탐지, 병합 셀·사진 행 표시, 합계 행 제외) |
| `match_parts.py` | `*.nodes.csv` + `parts.json` | `cad_bom.csv` (BOM 품목별 일치·유사·없음, CAD 개수, 노드 이름, 메모) + `cad_bom.unmatched.csv` |

## 준비

- **FreeCAD 1.1** (콘솔 `freecadcmd`). Windows 기본 경로 `C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe`, 다르면 `FREECAD_CMD` 환경변수.
- Node.js 20 이상, Python 3.10 이상 (표준 라이브러리만).

```bash
cd tools/twin-cad
npm install
```

## 사용 예

```bash
# 1) STEP → GLB + 노드 대장 (큰 어셈블리는 1~수 분)
node build_glb.mjs --step ../../cad/plant.step --out ../../frontend/src/twins/my-plant/assets/plant.glb \
     --uv "^Conv_0(01|13)$:40" --drop "^PRINT_0[234]$"

# 2) 파츠리스트 → JSON
python partslist.py "../../cad/Part List.xlsx" -o work/parts.json

# 3) CAD ↔ BOM 대조표 초안
python match_parts.py ../../frontend/src/twins/my-plant/assets/plant.nodes.csv work/parts.json -o work/cad_bom.csv
```

실제 프로젝트(컨베이어 분류기, STEP 72 MB)에서: FreeCAD 65초 · 노드 266 · 삼각형 76만 → 36만 · GLB 2.84 MB.
노드 대장의 바운딩은 수작업 측정값과 일치했습니다 (벨트 X 339~1021, 윗면 Z 71, 스토퍼 면 X 587.5 등).

## 규칙

- GLB 에는 **형상과 이름만** 넣습니다. 색은 웹에서 노드 이름 규칙으로 입힙니다 (헤드리스 FreeCAD 는 STEP 색을 잃습니다).
- `CAD_ROOT` 노드 안은 **CAD 좌표(mm, Z-up)** 그대로입니다. 배치 측정값·절차적 부품도 이 좌표로 두면 변환을 한 번만 합니다.
- three.js 는 노드 이름의 공백을 `_` 로, `[ ] . : /` 는 지웁니다 → 코드에서는 `three_name` 열을 씁니다. `dup_name=1` 인 노드는 이름이 겹쳐 `_1` 이 붙으므로, 바인딩할 노드면 CAD 에서 이름을 바꿉니다.
- 변환 결과(GLB·노드 대장)는 저장소에 커밋합니다 — 배포·CI 에 FreeCAD 가 필요 없게. 메시 덤프 캐시는 `tools/twin-cad/.cad-cache/<이름>` 에 생기고 커밋하지 않습니다 (`.gitignore`). `--skip-step` 은 이 캐시로 GLB 만 다시 만듭니다.
- 대조표는 **초안** 입니다. 이름이 전혀 다른 대체 부품(예: CAD 센서 BH4M ↔ BOM E3JK)은 사람이 확인해 장치 대장에 적습니다.
