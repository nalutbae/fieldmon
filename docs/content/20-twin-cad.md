---
title: 20. CAD · 파츠리스트로 3D 모델 만들기
nav: 20. CAD·파츠리스트 모델
group: 디지털 트윈 제작 (개발자)
description: 사용자 STEP 을 웹용 GLB 와 노드 대장으로 바꾸고, 파츠리스트와 대조해 장치 대장을 만들고, CAD 노드에 재질·이동부·센서 표시를 붙이는 방법
---

# 20. CAD · 파츠리스트로 3D 모델 만들기

설비 트윈의 형상은 **사용자가 실제 제작에 쓴 CAD(STEP)** 가 정본입니다. 이 장은 STEP 과 파츠리스트에서 시작해
웹에서 움직이는 3D 를 만들기까지의 과정을 `tools/twin-cad` 와 `runtime/cad.ts` 로 설명합니다.
CAD 가 없다면 끝의 "CAD 가 없을 때" 를 보세요.

![STEP 을 변환해 FieldMon 트윈으로 불러온 모습](assets/img/twin-dev-cad.png)
*컨베이어 분류기 STEP(72 MB)을 `build_glb.mjs` 로 변환해 `loadModel` 로 불러오고, 노드 이름 규칙으로 재질을 입힌 모습.
길이측정 스토퍼(CY1)는 `mover` 로 오르내리고, 분기 센서 광축은 `beam`, 벨트는 변환 때 만든 UV 로 흐릅니다.*

## 좌표와 단위

| 공간 | 단위 · 축 | 쓰는 곳 |
|---|---|---|
| **CAD 공간** | mm, Z 위, CAD 원점 | 배치 측정값(`layout.ts`), 이동 방향·스트로크, 센서 위치, 절차적 보충 부품, 워크피스 |
| 월드 (three.js) | m, Y 위 | 카메라·조명·라벨 오프셋 |
| FieldMon 기기 좌표 | 단위 없음, Z 위 | 기기 배치 뷰(9장) 전용 — 설비 트윈에서는 쓰지 않는다 |

`build_glb.mjs` 는 GLB 맨 위에 `CAD_ROOT` 노드를 두고 **CAD 공간 → 월드 변환을 그 노드 하나에만** 넣습니다
(`(x, y, z) mm → (x, z, −y) / 1000`, `--origin` 만큼 먼저 뺌). 그래서 CAD 노드의 위치·바운딩은 CAD 도면 값 그대로이고,
절차적 부품도 `CAD_ROOT` 안에 mm 로 넣으면 변환을 따로 신경 쓸 필요가 없습니다.

!!! warning "변환은 한 번만"
    CAD 를 다시 스케일·회전하는 그룹 안에 넣거나, 절차적 부품에 따로 거울(음수 스케일)을 주면 이중 변환·거울상이 됩니다.
    `CAD_ROOT` 의 변환은 행렬식 +1 인 순수 회전이라 면 방향·글자가 뒤집히지 않습니다.

## 도구 준비

| 도구 | 용도 |
|---|---|
| FreeCAD 1.1 (콘솔 `freecadcmd`) | STEP 읽기·면 단위 삼각분할 (어셈블리 계층·라벨 보존). 경로가 다르면 환경변수 `FREECAD_CMD` |
| Node.js 20+ · `tools/twin-cad` | `npm install` — gltf-transform · meshoptimizer |
| Python 3.10+ | 파츠리스트 추출·대조 (표준 라이브러리만) |

!!! note "왜 FreeCAD 인가"
    WASM 변환기(occt-import-js 등)는 큰 어셈블리 STEP 에서 빈 메시를 내는 경우가 있었습니다. FreeCAD 콘솔은 느리지만(72 MB STEP 에 약 1분) 계층·라벨을 그대로 줍니다.
    변환 결과 GLB 는 저장소에 커밋해, 배포·CI 에는 FreeCAD 가 필요 없게 합니다.

## 1단계 — STEP 준비 (CAD 담당자와)

변환 품질은 STEP 에서 결정됩니다. 가능하면 CAD 담당자에게 다음을 부탁합니다.

- **어셈블리 구조 유지** (AP214/AP242). 단일 솔리드 STEP 은 부품을 따로 움직일 수 없습니다.
- **의미 있는 부품 이름.** 이름이 노드 이름이 되어 장치 대장·바인딩의 키가 됩니다. 같은 이름이 여럿이면 웹에서 `_1`, `_2` 가 붙습니다.
- **움직이는 부품은 별도 바디** — 실린더 로드·스토퍼 블록·푸셔 머리·회전축.
- **그려진 자세 기록** — 실린더가 전진/후진 중 어느 자세로 그려졌는지 (웹에서 `poseExt` 로 씁니다).
- 워크피스(제품) 형상이 들어 있다면 이름을 알려 달라 — 변환 때 빼고 시뮬레이션이 그립니다.

## 2단계 — STEP → GLB + 노드 대장

```bash
cd tools/twin-cad && npm install
node build_glb.mjs --step ../../cad/plant.step \
     --out ../../plant-twin/src/assets/plant.glb \
     --uv "^Conv_0(01|13)$:40" \
     --drop "^PRINT_0[234]$" \
     --origin 850,75,-665
```

| 옵션 | 뜻 |
|---|---|
| `--uv "정규식:타일mm"` | 해당 노드 메시에 평면 UV (X/타일, Y/타일) — 벨트 이송 텍스처용 |
| `--drop "정규식"` | 노드(와 하위) 제외 — 워크피스·나사·포장재 |
| `--origin x,y,z` | 이 CAD 점(mm)이 월드 원점이 된다 — 예: 라인 중심·바닥 |
| `--tri-budget N` | 메시당 최대 삼각형 (기본 12,000, 초과분은 경계를 고정한 채 단순화) |
| `--skip-step` | FreeCAD 단계를 건너뛰고 캐시로 GLB 만 다시 (UV·제외 규칙만 바꿨을 때) |

실제 수치 (컨베이어 분류기): STEP 72 MB → FreeCAD 65초 · 노드 266 · 삼각형 76만 → 36만 · 고유 메시 148 · **GLB 2.84 MB**.

결과물:

- `plant.glb` — meshopt 압축 + 양자화. `runtime` 의 `loadModel` 로 바로 읽힙니다.
- `plant.nodes.csv` — **노드 대장**: `depth, name, three_name, type, tris, min/max x·y·z (CAD mm), size, dup_name, path`
- `plant.tree.txt` — 트리 요약 (grep 용)

!!! tip "삼각형이 폭증하면"
    구매품(센서·밸브)의 나사산·각인이 원인입니다. 처음 시도에서 작은 허용 오차로 970만 삼각형이 나왔고,
    각도 편차 0.45 rad + 최소 선형 편차 0.1 mm(`CAD_ANG`, `CAD_TOL_MIN`) + 메시당 예산으로 36만이 되었습니다.

## 3단계 — 노드 대장 읽기

노드 대장의 바운딩은 **CAD 좌표 mm** 입니다. 배치·치수는 눈대중 대신 여기서 읽습니다.

```bash
grep -E ",(Conv_001|BLOCK_002|BYD50-DDT|BH4M-PDT007)," plant.nodes.csv
```

| 노드 | 바운딩 (CAD mm) | 읽은 값 |
|---|---|---|
| `Conv_001` | X 339~1021, Z 49~71 | 컨베이어1 벨트 길이 682, 벨트 윗면 Z 71 |
| `BLOCK_002` | X 587.5~617.5 | 길이측정 스토퍼 면 X 587.5 |
| `BYD50-DDT` | X 572~584 | 길이측정 센서1 광축 X ≈ 578 (스토퍼 면 −9) |
| `BH4M-PDT007` | X 737~763 | 분기 센서 광축 X 750 (스토퍼보다 58 mm 상류 — 21장 정합성 검증의 근거) |

이 값들은 그 전에 손으로 측정해 둔 값과 일치했습니다. 측정값은 배치표에 근거와 함께 옮깁니다 (8단계).

## 4단계 — 파츠리스트 추출

```bash
python partslist.py "../../cad/Part List.xlsx" -o work/parts.json
# → 시트 'Part list' · 머리글 3행 {'No','제품명','용 도','모델명','제조사','수량(EA)'} · 품목 41개 (사진 붙은 행 33)
```

- 머리글 행·열을 자동으로 찾아 `no · use · name · spec · maker · qty` 로 맞춥니다. 안 되면 `--sheet` · `--header-row`.
- **병합 셀**은 채우되 `merged` 로 표시합니다 — 여러 행이 한 품목인 BOM 에서 수량을 두 번 세지 않게.
- 합계 행은 뺍니다. 사진이 붙은 행은 `photo: true` — 판매처 사진은 저작권 때문에 웹에 쓰지 않습니다.

## 5단계 — CAD ↔ BOM 대조

```bash
python match_parts.py plant.nodes.csv work/parts.json -o work/cad_bom.csv
# → BOM 41품목: 일치 8 · 유사 8 · 없음 25
#   No  7 BYD30-DDT   similar CAD 3  CAD 는 BYD50 — BOM BYD30 (대체 형상 가능성)
#   No 15 KAW101-M5BT similar CAD 1  CAD 는 KAW20102 — BOM KAW101 (대체 형상 가능성)
```

| 결과 | 뜻 | 처리 |
|---|---|---|
| exact | 모델명이 CAD 노드 이름에 그대로 있다 | 장치 대장에 노드 연결. 수량이 다르면 확인 (`memo` 의 `수량 BOM ≠ CAD`) |
| similar | 계열은 같고 숫자가 다르다 (BYD30 ↔ BYD50), 또는 모델명 토큰만 맞다 (D-C72K ↔ C72-Switch) | CAD 작성자가 라이브러리의 비슷한 모델로 그렸다. **형상은 CAD, 사양은 BOM** — 정보 카드에 "CAD 형상 BYD50 (BOM BYD30)" 처럼 병기 |
| none | CAD 에 없다 | 동작에 필요하면 절차적 모델로 보충 + `[추정]` 배치, 동작과 무관하면(콤프레셔·덕트·단자대) 3D 에서 뺀다 — 둘 다 사람에게 확인 |
| `cad_bom.unmatched.csv` | BOM 어디에도 안 걸린 CAD 부품 | 프로파일·브라켓·판금은 정상. 센서·밸브처럼 보이면 **이름이 전혀 다른 대체 모델** (예: CAD 센서 BH4M ↔ BOM E3JK) — 사람이 연결 |

대조표는 초안입니다. 도구가 못 잡는 대체(이름이 전혀 다른 모델)와 수량 차이는 사진·도면으로 확인해 장치 대장에 적습니다.

## 6단계 — 장치 대장

장치 대장은 설비 트윈의 **중심 표**입니다. 3D 의 선택 단위 · 정보 카드 · I/O 강조 · 시뮬레이션 장치 · FieldMon 기기가 모두 이 표의 키로 이어집니다.

```ts
// data/units.ts — 장치 대장 (예)
export interface Unit {
  key: string                      // 장치 키 — 3D 선택·시뮬레이션·명령에서 같은 이름 (예: 'CY1')
  label: string                    // 화면 이름
  kind: 'cylinder' | 'sensor' | 'conveyor' | 'robot' | 'panel' | …
  parts: number[]                  // 파츠리스트 No (첫 번째가 대표 부품)
  io: string[]                     // I/O 주소 원문 (P00007 …) — 리드스위치·코일·센서
  cad?: {
    nodes: string[]                // 이 장치를 이루는 CAD 노드 (라벨 원문)
    moving?: { nodes: string[]; dir: [number, number, number]; stroke: number; poseExt: number }
    glow?: { node: string; io: string; color: string }[]       // 오토스위치·표시등
    beam?: { from: string; to: string; io: string; z: number }  // 광축 (미러형: 센서 ↔ 반사판)
    note?: string                  // "CAD 형상 BYD50 (BOM BYD30)"
  }
  fieldmon?: { slave: number }     // FieldMon 기기 국번 — 정보 카드의 SCADA 값, 선택 공유 (23장)
  placement: { source: string; verified: boolean }   // 위치 근거 — 'CAD ASSY_SUB004' | '추정: …'
}

export const UNITS: Unit[] = [
  {
    key: 'CY1', label: '길이측정 스토퍼', kind: 'cylinder', parts: [27, 24, 23],
    io: ['P00007', 'P00008', 'P00020', 'P00021'],
    cad: {
      nodes: ['ASSY_SUB004'],
      moving: { nodes: ['ACP-B106001Rod002', 'SN-1018', 'SN-1019', 'BLOCK_002'], dir: [0, 0, -1], stroke: 60, poseExt: 1 },
      glow: [{ node: 'C72-Switch008', io: 'P00007', color: 'red' }, { node: 'C72-Switch009', io: 'P00008', color: 'red' }],
    },
    fieldmon: { slave: 4 },
    placement: { source: 'CAD ASSY_SUB004', verified: true },
  },
  {
    key: 'PH2', label: '분기 센서', kind: 'sensor', parts: [15], io: ['P0000D'],
    cad: { nodes: ['ASSY_SUB003'], beam: { from: 'BH4M-PDT007', to: 'MS-2A002', io: 'P0000D', z: 95 },
           note: 'CAD 형상 BH4M-PDT (BOM E3JK-RR12-C)' },
    fieldmon: { slave: 3 },
    placement: { source: 'CAD ASSY_SUB003', verified: true },
  },
]
```

장치 대장을 만드는 순서:

1. `plant.tree.txt` 로 어셈블리 단위(서브어셈블리)를 훑고, 장치 단위로 묶습니다.
2. 대조표의 BOM 번호를 붙이고, I/O 표의 주소를 장치에 나눠 줍니다. **모든 I/O 주소가 어떤 장치에 속해야** 합니다 (남는 주소 = 빠진 장치).
3. 움직이는 장치는 이동부 노드·방향·스트로크(모델명 S60 → 60)·그려진 자세를 적습니다.
4. FieldMon 국번은 레지스터 맵을 정할 때(23장) 채웁니다.
5. 공정 담당자와 검토합니다 — 코드가 아니라 표로 읽힙니다.

## 7단계 — 웹에서 붙이기

`runtime/cad.ts` 가 장치 대장을 화면에 옮기는 도구입니다.

```ts
import plantUrl from './assets/plant.glb?url'
import { applyMaterials, beam, cadNode, cadSpace, indicator, loadModel, mover, Travel } from '../runtime'

const model = await loadModel(plantUrl, { signal: ctx.signal })   // 같은 URL 은 한 번만 내려받는다
stage.scene.add(model.root)
const cad = cadSpace(model.root)                                   // CAD 공간 (mm, Z-up)
const unmatched = applyMaterials(cad, MATERIAL_RULES, MAT.steel)   // 규칙 밖 메시 이름 목록

for (const u of UNITS) {
  if (u.cad?.moving) movers[u.key] = mover(cad, u.cad.moving.nodes, { name: u.key, ...u.cad.moving })
  for (const g of u.cad?.glow ?? []) glows.push({ io: g.io, ind: indicator(cad, g.node, '#ef4444') })
  if (u.cad?.beam) beams.push({ io: u.cad.beam.io, b: beam(cad, u.cad.beam.from, u.cad.beam.to, { z: u.cad.beam.z }) })
}

stage.onFrame(() => {
  for (const [key, m] of Object.entries(movers)) m.set(sim.cyl[key].ext)   // 시뮬레이션(또는 섀도) 상태를 읽기만
  for (const g of glows) g.ind.set(sim.io(g.io))
  for (const b of beams) b.b.set(sim.io(b.io))
})
```

### 재질 규칙

헤드리스 변환은 STEP 색을 잃습니다. 색은 **노드 이름 규칙**으로 입힙니다 — 위에서부터 첫 일치이므로 구체적인 규칙을 위에 둡니다.

```ts
const MATERIAL_RULES: MaterialRule[] = [
  { self: /^Conv_0(01|13)$/, material: MAT.belt },          // 벨트 (변환 때 UV)
  { self: /^Conv_0/, material: MAT.convFrame },             // 나머지 컨베이어 부품
  { any: /^PROFILE/, material: MAT.alu },                   // 자신 또는 조상 이름
  { self: /^PLATE_03/, material: MAT.steel },               // 예외를 먼저
  { self: /^PLATE/, material: MAT.plate },
  { self: /Rod/, material: MAT.rod },
  { all: [/^KGX-LMD21G/, /^TOP_CASE/], material: MAT.btnGreen },   // 조상 체인에 모두
  { any: /^E3JK|^BH4M|^BYD50/, material: MAT.sensor },
]
```

`applyMaterials` 가 돌려주는 **규칙 밖 메시 목록**이 화면의 "회색 덩어리" 입니다. 스크린샷과 함께 보며 규칙을 채웁니다.
재질 값(금속감·거칠기)은 설비 전체에서 한 팔레트를 쓰고, 금속이 검게 보이면 metalness 를 0.5~0.7 로 낮춥니다.

### 움직이는 부품의 원점

| 도구 | 쓰임 | 핵심 |
|---|---|---|
| `mover(cad, 노드들, { dir, stroke, poseExt })` | 실린더 로드·스토퍼·푸셔·리프트 | 노드들을 한 그룹으로 **attach**(월드 유지)하고 `set(ext)` 로 `dir × (ext − poseExt) × stroke` 만큼 옮긴다 |
| `rotor(cad, 노드들, { pivot, axis })` | 회전 테이블·밸브·팔 | 회전축 점(CAD mm)에 그룹을 두고 붙인다 |
| `cadBounds(cad, 노드)` | 위치 계산 | CAD 공간 바운딩 (mm) |

- `poseExt` 는 **CAD 에 그려진 자세의 전진량**입니다. 스토퍼가 전진 상태로 그려졌으면 1, 푸셔가 후진 상태면 0.
- 노드를 다른 그룹으로 옮길 때 `add` 를 쓰면 위치가 틀어집니다 — 도구들은 `attach` 를 씁니다.
- 원점이 회전축이 아닌 노드를 직접 돌리면 엉뚱하게 돕니다 — 반드시 `rotor` 나 빈 그룹으로 감쌉니다.
- 바인딩(19장)의 `spin` · `rotate` · `level` 도 같은 원칙입니다 (회전축·바닥이 노드 원점).

### 센서 · 표시등 · 벨트 · 워크피스

- **광축** — 미러형은 `beam(cad, 센서, 반사판, { z })` (센서 ↔ 반사판 바운딩 중심 사이 원기둥, 높이는 CAD 광축 높이). 확산형은 센서에서 라인 쪽으로 짧은 원뿔.
- **오토스위치·표시등** — `indicator(cad, 노드, 색)` 은 값이 바뀔 때만 재질을 교체합니다 (매 프레임 교체 금지).
- **벨트** — 변환 때 `--uv` 로 길이 방향 UV(예: 40 mm 타일)를 만들고, 텍스처 `offset.x = −이송거리 / 40` 으로 흐르게 합니다 (`Travel`).
- **워크피스** — CAD 에 들어 있는 제품 형상은 `--drop` 으로 빼고, 시뮬레이션이 개수·위치를 관리해 CAD 공간(mm)에 그립니다.

### CAD 에 없는 부품

동작에 필요한데 CAD 에 없는 부품(나중에 추가된 로봇·카메라·센서·두 번째 스토퍼)은 **절차적 모델**로 CAD 공간에 보충합니다.

- 같은 부품이 CAD 에 있으면 노드를 `clone(true)` 해서 재사용합니다 (예: 1차 스토퍼를 복제해 게이트 스토퍼).
- 위치는 공정 순서·도달 범위로 정하되 `placement.verified: false` 와 근거를 적고, 화면의 정보 카드에 **"추정"** 으로 보입니다.
- 동작과 무관한 부품(콤프레셔·덕트·단자대)은 그리지 않아도 됩니다 — 보고서에 남깁니다.

### 정보 카드

장치를 누르면 장치 대장에서 카드를 만듭니다. 설비 트윈의 신뢰도는 이 카드에서 드러납니다.

| 칸 | 출처 |
|---|---|
| 이름 · 파츠리스트 No · 품명 · 규격 · 제조사 · 수량 | 장치 대장 `parts` → 파츠 표 |
| CAD 형상 메모 | `cad.note` ("CAD 형상 BYD50 (BOM BYD30)") |
| I/O 주소와 현재값 | `io` → 시뮬레이션(또는 섀도) 상태 |
| 추정 표시 | `placement.verified === false` → 노란 "추정" 칸과 근거 |
| **SCADA 값** | `fieldmon.slave` → `ctx.sample([국번, 포인트])` — FieldMon 이 폴링한 같은 장치의 값 (23장) |

## 8단계 — 배치 측정과 추정 관리

시뮬레이션에 필요한 위치(센서 광축, 스토퍼 면, 푸셔 머리, 벨트 범위)는 **배치표 하나**에 근거와 함께 둡니다.

```ts
// data/layout.ts — 모든 값은 CAD 좌표(mm)
/** 벨트 윗면 높이 [CAD Conv_001 Z 49~71] */
export const BELT_Z = 71
/** 스토퍼 블록 상류면 X [CAD BLOCK_0xx] / 게이트는 [추정] */
export const STOPPER_X = { CY1: 587, CY2: 808, CY4: 1000 /* [추정 — CAD 에 없음, 1차 스토퍼 복제] */ }
/** 센서 검출 X [CAD] (SZ3 는 추정 — CAD −76 으로는 대형 75mm 를 못 가려 −65 로 옮김, 확인 필요) */
export const SENSOR_X = { SZ1: 578, SZ2: 534, SZ3: 522 }
```

- 태그는 `[CAD 노드명]` (측정) 또는 `[추정 — 이유]` 두 가지뿐입니다. 눈대중 값은 없습니다.
- 추정값은 `estimates.ts` 목록으로도 모아 화면의 "가정·정보" 탭에 보입니다 — 현장 확인이 끝나면 지웁니다.
- CAD 측정값 때문에 PLC 가 의도대로 돌지 않으면(예: 센서 위치) 값을 몰래 바꾸지 말고 21장의 정합성 검증 절차대로 기록합니다.

## CAD 가 없을 때

절차적 모델로 시작합니다. 프리미티브(상자·원기둥·관)로 설비를 만들되 **CAD 와 같은 규칙**을 지키면 나중에 CAD 로 바꿔도 나머지가 그대로입니다.

- 모델링 단위 mm, CAD 공간과 같은 축으로 (Z 위). 설비 원점·라인 기준을 정해 배치표에 둔다.
- 움직이는 부품은 별도 그룹, 이름은 장치 대장 키와 맞춘다.
- 치수는 파츠리스트 모델명(실린더 S60 → 스트로크 60, 컨베이어 700×80)·사진(알려진 길이로 mm/px)에서 — 모두 `[추정]` 태그.
- 참고: `examples/factory-line/machines.ts` (절차적 설비 10대).

## 용량 · 성능 예산

| 항목 | 목표 | 넘으면 |
|---|---|---|
| 장면 전체 삼각형 | 데스크톱 150만 · 저사양/원격 50만 이하 | `--tri-budget` 을 낮춘다, 안 보이는 내부 부품 `--drop` |
| 그리기 호출 (draw call) | 300 이하 | 같은 재질 메시 병합, 반복 부품 인스턴싱 |
| 트윈 하나의 모델 용량 | 압축 후 10 MB 이하 | meshopt 압축 (기본), 텍스처 축소 |
| 첫 표시까지 | 사내망 3초 이하 | 모델 분할, 배경은 나중에 |
| 프레임 | 대상 PC 에서 30fps 이상 | 그림자·투명·후처리 끄기 |

## 3D 함정 (실제로 겪은 것)

| 증상 | 원인 | 해결 |
|---|---|---|
| STEP 변환 결과가 빈 메시 | WASM 변환기가 큰 어셈블리를 못 읽음 | FreeCAD 콘솔 (`build_glb.mjs`) |
| GLB 삼각형 수백만 | 나사산·각인 + 작은 허용 오차 | 각도 편차·최소 편차 + 메시당 예산 |
| 전부 회색·색 없음 | 헤드리스 변환은 색을 잃음 | 이름 규칙 재질 (`applyMaterials`) |
| 노드를 못 찾음 | three.js 가 공백→`_`, `[ ] . : /` 제거 | 라벨 원문을 적고 `cadName()` 으로 찾기 (노드 대장 `three_name` 열) |
| 옮긴 노드 위치가 틀어짐 | `add` 는 로컬 변환 유지 | `attach` (월드 유지) |
| 실린더가 반대로·두 배로 움직임 | 그려진 자세 무시, 방향 부호 | `poseExt`, `dir` 을 CAD 좌표로 |
| 모델이 누워 있거나 거울상 | 변환 중복, 음수 스케일 | 변환은 `CAD_ROOT` 한 번 |
| 라벨이 허공에 뜸 | 바운딩에 호스·광축까지 포함 | 오버레이 메시는 `pickable=false`, 라벨 위치는 본체 노드 기준 |
| 금속이 검게 보임 | metalness 높음 + 어두운 환경 | metalness 0.5~0.7, 환경광 |
| 컨베이어 끝이 깜빡임 | 면이 같은 평면 (z-fighting) | 한쪽을 조금 길게·띄우기 |

## 보안과 저작권

- 설계 CAD 는 기밀일 수 있습니다. 웹으로 내보내는 GLB 는 누구나 받아 볼 수 있으므로 `--drop`·단순화로 **내부 형상을 지운 것만** 배포합니다.
- 업체 부품 CAD 와 판매처 사진은 배포 조건을 확인합니다. 의심스러우면 절차적 모델로 대체합니다.
