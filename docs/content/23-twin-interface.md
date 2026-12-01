---
title: 23. FieldMon 통신 인터페이스 맞추기
nav: 23. 통신 인터페이스
group: 디지털 트윈 제작 (개발자)
description: 레지스터 맵 JSON 하나로 FieldMon 데이터셋 · 트윈 서버 · PLC 프로그램 · 트윈 화면의 통신 인터페이스를 맞추고, 실제 값으로 검증하는 방법
---

# 23. FieldMon 통신 인터페이스 맞추기

설비 트윈과 FieldMon 이 "같은 설비" 를 보려면, **같은 주소를 같은 방법으로 해석**해야 합니다.
PLC 프로그래머가 `D03020.0` 에 넣은 비트를 FieldMon 은 국번 2 의 '투입 센서' 로 읽고, 트윈 서버도 같은 비트로 센서를 켜고, 트윈 화면은 그 센서를 눌렀을 때 같은 값을 보여 줘야 합니다
(아래 예제 맵 기준).
이 장은 그것을 **레지스터 맵 JSON 하나**로 맞추고 도구로 검증하는 방법입니다. 도구는 `tools/twin-interface/regmap.py` 입니다.

## 인터페이스의 세 층

| 층 | 무엇이 맞아야 하나 | 원본 |
|---|---|---|
| 데이터 | 기기(국번) · 블록 시작 주소 · 포인트 이름 · 레지스터 오프셋 · 비트 · 형식(부호) · 배율 · 단위 · 알람 범위 | **레지스터 맵 JSON** |
| 전송 | Modbus TCP · 기능 코드(FC03 읽기 / FC06·FC16 쓰기) · 바이트 순서 · Unit ID · 폴링 주기 · 한 번에 읽는 개수(≤125) | 맵의 `transport` + FieldMon 통신 설정 |
| 화면 | 3D 장치 키 ↔ FieldMon 국번 · 선택 공유 · 정보 카드의 SCADA 값 · 명령 버튼 | 장치 대장의 `fieldmon.slave` (20장) |

{{svg: twin-interface.svg}}

## 레지스터 맵 형식

`tools/twin-interface/regmap.example.json` 이 형식 예입니다 (기기 5 · 포인트 26).

```json
{
  "title": "예제 라인 레지스터 맵", "version": "0.1",
  "plc_base": "D03000", "block_size": 20,
  "transport": { "protocol": "Modbus TCP", "port": 502, "byte_order": "ABCD (워드 빅 엔디언)" },
  "command": { "addr": 900, "plc": "D03900", "slave": 1, "codes": { "1": "시작", "2": "정지", "3": "알람 리셋" } },
  "devices": [
    { "slave": 1, "start": 0, "name": "메인 PLC", "points": [
        { "r": 0, "name": "운전", "src": "plc.flags", "bit": 0 },
        { "r": 0, "name": "비상정지", "src": "plc.flags", "bit": 1, "max": 0.5 },
        { "r": 1, "name": "알람코드", "src": "plc.alarm", "max": 0 },
        { "r": 5, "name": "하트비트", "src": "plc.hb" } ] },
    { "slave": 2, "start": 20, "name": "입력 I/O", "points": [
        { "r": 0, "name": "투입 센서", "src": "io.i0", "bit": 0 },
        { "r": 0, "name": "CY1 전진", "src": "io.i0", "bit": 2 } ] },
    { "slave": 4, "start": 60, "name": "로봇1", "vars": { "n": 0 }, "points": "robot" }
  ],
  "templates": {
    "robot": [
      { "r": 2, "name": "팁 X", "src": "rob.{n}.x", "type": "i16", "unit": "mm" },
      { "r": 5, "name": "모터 온도", "src": "rob.{n}.temp10", "type": "i16", "scale": 0.1, "unit": "℃", "max": 70 } ]
  }
}
```

| 필드 | 뜻 |
|---|---|
| `plc_base` | Modbus 주소 0 이 PLC 의 어느 디바이스인가 (주소표 문서용) |
| `block_size` | 기기마다 할당하는 워드 수. 기기 k 의 `start = (k − 1) × block_size` 를 권장 |
| `devices[].slave` | FieldMon 기기 국번 (= 장치 대장의 `fieldmon.slave`) |
| `points[].r` | 블록 안 레지스터 오프셋 (0부터) |
| `bit` | 비트 포인트 (0 = LSB, 0~15). 같은 `r` 에 여러 비트 |
| `type` | `u16`(기본) · `i16` (2의 보수 — 좌표·온도처럼 음수가 될 수 있는 값) |
| `scale` | 공학값 = 레지스터 × scale (예: 0.1 → PLC 는 값 × 10 을 정수로) |
| `min` · `max` | FieldMon 알람 범위 (`alarm_min` · `alarm_max`) |
| `src` | 트윈 서버 안의 값 이름 — sim 모드에서 레지스터를 채우는 키 (22장) |
| `templates` · `vars` | 같은 구성의 기기(로봇 4대 등)를 한 번만 적기. `{n}` 이 `vars.n` 으로 바뀐다 |
| `command` | 명령 레지스터 — 읽기 블록 밖의 한 워드에 코드를 쓴다 |
| `tags` · `relations` | (선택) FieldMon 태그·관계 |

## 맵 설계 규칙

| 규칙 | 이유 |
|---|---|
| 기기는 **의미 단위** — 메인 PLC · 입력 I/O · 출력 I/O · 로봇1 · 서보1 … | FieldMon 화면·알람·트윈 장치와 1:1 로 이어진다 |
| 블록 크기를 고정(예: 20워드)하고 빈 워드는 예약(0) | 나중에 포인트를 추가해도 주소가 밀리지 않는다 |
| I/O 는 **이미지 워드**로 (16비트 = 접점 16개) | 레지스터 수가 적고, PLC 는 P 워드를 MOV 한 번으로 채운다 |
| **하트비트** 워드 (매 스캔·매 초 +1) | 멈추면 통신 정지로 판단 — FieldMon·트윈 모두 |
| 실수는 정수로 (×10, ×100) + `scale` | 16비트 정수가 가장 호환성이 좋다 |
| 음수가 될 수 있으면 `i16` | 좌표·온도·편차 |
| 명령은 **코드 하나** (1 시작 · 2 정지 …), PLC 가 처리 후 0 으로 | 비트 여러 개를 직접 쓰면 경합·잔류가 생긴다 |
| 한 기기 블록 ≤ 125 워드 | Modbus FC03 한 번에 읽는 최대 개수 |
| 주소가 겹치지 않게 | PLC 이더넷 모듈이 Unit ID 를 무시해도 된다 (FieldMon 은 국번을 Unit ID 로 보낸다) |

## FieldMon 대응 규칙

모든 도구(데이터셋 생성 · 등록 · 검증 · 트윈 서버)가 같은 규칙을 씁니다.

| 맵 | FieldMon |
|---|---|
| `slave` | 기기 `slave_address` |
| `start` | 기기 `mb_start`, `mb_function = 3` (FC03 Holding Registers), `mb_count` = 자동 |
| `r` | 포인트 `byte_index = r × 2`, `byte_length = 2` |
| `type` | `data_type` = `INT16` (`i16`) / `UINT16` |
| `bit` | `bit_index` |
| `scale` · `unit` · `min` · `max` | `scale` · `unit` · `alarm_min` · `alarm_max` |
| `transport.byte_order` | 포인트 `byte_order = ABCD` |
| 통신 설정 | 프로토콜 `modbus_tcp`, 호스트·포트 = PLC 이더넷 모듈 (또는 sim 모드 트윈 서버), 폴링 주기 |

## 도구

```bash
cd tools/twin-interface
python regmap.py check   map.json                                   # ① 맵 점검
python regmap.py doc     map.json -o ../../docs/REGMAP.md           # ② PLC 주소표
python regmap.py dataset map.json --id my-line --name "우리 라인" -o ../../backend/app/datasets/my_line.py   # ③-a 데이터셋
python regmap.py apply   map.json --url http://localhost:8710 --modbus 192.168.0.10:502                      # ③-b 즉시 등록
python regmap.py verify  map.json --url http://localhost:8710 --modbus 192.168.0.10:502                      # ④ 검증
```

### ① check — 맵 점검

국번 중복, 블록 겹침·넘침, 같은 레지스터의 원천 키 충돌, 비트 중복·범위, 워드와 비트 혼용, 명령 주소가 읽기 블록 안에 있는지, 태그가 없는 포인트를 가리키는지를 봅니다.

```
LINK 분류기 SCADA 레지스터 맵 v1.0 — 기기 16 · 포인트 178 · 읽기 영역 0~319 (D03000~D03319) · 명령 900
통과
```

### ② doc — PLC 주소표

PLC 담당자에게 주는 Markdown 표입니다 (Modbus 주소 · PLC 디바이스 · 이름 · 형식 · 배율 · 원천 키 · 비고, 명령 레지스터 처리 규칙).
**생성 문서이므로 직접 고치지 않습니다** — 맵을 고치고 다시 만듭니다.

### ③ FieldMon 에 넣기 — 두 가지 방법

| 방법 | 언제 | 하는 일 |
|---|---|---|
| **dataset** (영구) | 제품·현장 배포 | 맵에서 데이터셋 모듈(`backend/app/datasets/<id>.py`)을 생성 → `datasets/__init__.py` 에 등록 → **Settings → 데이터셋 프로파일** 에서 전환 → **통신 설정**을 Modbus TCP 로 |
| **apply** (즉시) | 개발·시운전 | 실행 중인 FieldMon(빈 데이터셋)에 REST 로 기기·포인트를 등록하고 `--modbus` 면 통신 설정까지 |

생성된 데이터셋은 FieldMon 의 데이터셋 검증기를 그대로 통과합니다 (LINK 맵: 기기 16 · 포인트 178).
`apply` 는 같은 국번이 있으면 멈추고, `--replace` 를 주면 그 기기를 지우고 다시 등록합니다.

### ④ verify — 구성과 실제 값 대조

두 단계로 봅니다.

1. **구성** — FieldMon 에 등록된 기기·포인트가 맵과 같은가 (`mb_start` · `byte_index` · `data_type` · `bit_index` · `byte_order` · `scale`, 맵에 없는 포인트)
2. **값** — PLC(또는 sim 모드 트윈 서버)를 **직접 Modbus 로 읽어 맵대로 해석한 값**과 **FieldMon 이 해석해 보여 주는 값**(WebSocket 스냅샷)을 3번 비교합니다.
   값이 계속 변하는 포인트가 있으므로 한 번이라도 맞으면 일치, 계속 0 인 포인트는 판단 보류로 셉니다.

```
[구성] 기기 16 · 포인트 178 — 일치
[값] 3회 대조 — 일치 178/178 · 계속 0 이라 판단 보류 75
통과
```

일부러 틀린 맵(블록 시작 주소 1 차이, 배율 누락)으로 검증하면 이렇게 잡습니다.

```
[구성] 기기 16 · 포인트 178 — 불일치 2건
   국번 5: fieldmon mb_start 80 fc 3 ≠ 맵 start 81 fc 3
   국번 14 '온도 PV': scale fieldmon 0.1 ≠ 맵 1.0
[값] 3회 대조 — 일치 170/178 · 계속 0 이라 판단 보류 72
   불일치 국번 5 '로드셀 무게'   … (7건)
   불일치 국번 14 '온도 PV'
실패 10건
```

!!! tip "언제 verify 를 돌리나"
    맵을 바꿀 때마다, PLC 프로그램을 내려받을 때마다, 실제 PLC 로 전환한 첫날. CI 에서는 sim 모드 트윈 서버를 띄워 `verify` 를 돌리면
    "맵 ↔ 트윈 서버 ↔ FieldMon" 세 곳이 어긋나는 것을 커밋 단계에서 막을 수 있습니다. 실패하면 종료 코드 1 입니다.

## 트윈 서버·트윈 화면 쪽 맞추기

| 위치 | 맞출 것 | 확인 |
|---|---|---|
| 트윈 서버 sim 모드 | 맵의 모든 `src` 에 값을 채우는 함수가 있다 | 서버 시작 시 빠진 `src` 가 있으면 시작 거부 |
| 트윈 서버 plc 모드 | 맵의 `type`·`scale`·`bit` 로 해석 | `regmap verify --modbus <PLC>` 와 섀도 불일치 목록 |
| 트윈 모듈 | 3D 장치 키 → 국번 표 (장치 대장 `fieldmon.slave`) | 3D 클릭 → Live Monitor 에서 같은 기기 선택 · 정보 카드 SCADA 값 = Live Monitor 값 |
| 명령 | 트윈 버튼 → `ctx.write(국번, command.addr, 코드)` → FieldMon `/api/io/write` | sim 모드에서 정지 → 트윈 서버 상태 변화, 실제 PLC 에서 명령 레지스터 0 복귀 |

!!! note "FieldMon 1.0 과 쓰기"
    FieldMon 1.0 은 읽기(폴링)만 합니다. 명령을 보내려면 백엔드에 Modbus 쓰기 API 를 추가해야 합니다 — [24장](24-twin-deploy.md#명령-쓰기-기능-추가).
    읽기만 하는 감시용 트윈은 이 장의 나머지 내용만으로 충분합니다.

## PLC 쪽 할 일

`regmap doc` 으로 만든 주소표와 함께 PLC 담당자에게 전달합니다.

1. PLC 이더넷 모듈을 **Modbus TCP 서버**로 설정하고, 홀딩 레지스터 시작 디바이스를 `plc_base` 로 지정합니다 (설정이 다르면 맵의 `plc_base` 만 바꿔 문서를 다시 만든다).
2. 매 스캔 맵대로 블록을 채웁니다 — I/O 이미지는 P 워드 MOV, 실적·상태는 해당 D 영역 복사, 실수는 ×10 정수.
3. 하트비트를 증가시킵니다.
4. 명령 레지스터: 0 이 아니면 해당 루틴(HMI 버튼과 같은 처리) 실행 → 0 으로 되돌림. 비상정지·수동 모드 등 안전 조건은 PLC 가 판단합니다.
5. 동시 접속 수를 확인합니다 — FieldMon 과 트윈 서버(섀도)가 각각 연결합니다.
6. 단독 시험: 노트북의 Modbus 도구로 블록을 읽어 하트비트가 오르는지 → `regmap verify`.

## 변경 관리

- 맵에는 `version` 을 두고, 바꿀 때마다 올리고 바뀐 내용을 적습니다.
- 맵을 바꾸면 **생성물을 모두 다시 만듭니다** — PLC 주소표, FieldMon 데이터셋, (트윈 서버는 같은 파일을 읽으므로 재빌드).
- 포인트 이름을 바꾸면 FieldMon 의 태그·알람 규칙·트윈 바인딩이 끊깁니다. 이름은 약속이므로 바꿀 때는 공지하고, 트윈 머리의 **점검** 칩으로 확인합니다.
- 주소를 옮기는 변경은 PLC 프로그램과 같은 날 반영합니다. 어긋난 동안에는 `verify` 가 실패합니다.

## 흔한 불일치

| 증상 | 원인 | 확인 |
|---|---|---|
| 값이 256 배·엉뚱하게 큼 | 바이트 순서 (ABCD ↔ DCBA/BADC) | 맵 `byte_order` 와 FieldMon 포인트 `byte_order` |
| 모든 값이 이웃 레지스터 값 | 주소 1 차이 — Modbus 도구의 4xxxx(1부터) 표기 혼동 | 0부터 세는지 확인, `verify` 의 블록 시작 대조 |
| 음수가 65,5xx 로 보임 | 부호 (`u16` 로 읽음) | `type: i16` |
| 10배·100배 차이 | 배율 누락·중복 | PLC 의 ×10 과 맵 `scale` |
| 비트가 엉뚱한 센서 | 비트 번호 (0 = LSB, XG5000 `.A` = 10) | 주소표의 16진 비트 표기 |
| 일부 기기만 응답 없음 | Unit ID 검사, 블록이 공개 범위 밖 | PLC 이더넷 모듈 설정, `check` 의 읽기 영역 |
| 명령이 한 번만 먹힘 | PLC 가 0 으로 되돌리지 않음, 또는 SCADA 가 같은 코드를 반복 | 명령 레지스터 처리 규칙 |
| 트윈은 움직이는데 FieldMon 값은 정지 | 트윈은 sim, FieldMon 은 다른 대상을 폴링 | 머리 칩(데이터 출처) · 통신 설정 호스트 |
