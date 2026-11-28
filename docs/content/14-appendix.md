---
title: 부록
nav: 부록
group: 참고
description: 용어집, 기본값과 한계값, 바이트 순서 참조표, Modbus 코드, API 요약
---

# 부록

## 용어집

| 용어 | 설명 |
|---|---|
| **국번 · 슬레이브 주소** | RS-485 버스에서 기기를 구분하는 번호 (1~247) |
| **unit id** | Modbus TCP 에서 게이트웨이 뒤 기기를 구분하는 번호. FieldMon 은 슬레이브 주소를 그대로 씁니다 |
| **마스터 · 슬레이브** | 요청을 보내는 쪽(마스터)과 응답하는 쪽(슬레이브). Modbus 로 수신할 때 FieldMon 이 마스터입니다 |
| **폴링** | 마스터가 기기들을 차례로 주기적으로 읽는 방식 |
| **레지스터** | Modbus 의 16비트(2바이트) 데이터 칸. Holding(4xxxx, 읽기·쓰기) · Input(3xxxx, 읽기 전용) |
| **코일 · 디지털 입력** | Modbus 의 1비트 데이터. 코일(0xxxx) · 디지털 입력(1xxxx) |
| **기능 코드** | Modbus 요청의 종류 번호 (01 · 02 · 03 · 04 …) |
| **프레임** | 통신으로 주고받는 한 덩어리의 바이트 |
| **페이로드** | 프레임에서 헤더와 CRC 를 뺀 데이터 영역. 포인트 시작 바이트의 기준 |
| **CRC** | 데이터가 깨졌는지 검사하는 값 (FieldMon · Modbus RTU 는 CRC-16) |
| **바이트 순서 (엔디언)** | 여러 바이트로 된 값을 보내는 순서 |
| **워드** | 2바이트 (= 레지스터 하나) |
| **스케일** | 원시값에 곱해 공학 단위 값으로 바꾸는 배율 |
| **포인트** | 기기 페이로드 안의 값 하나의 해석 규칙 |
| **태그** | 이름 · 경보 기준 · 이력을 가진 관리 단위의 값 |
| **파생(수식) 태그** | 다른 태그로 계산한 태그 |
| **전이** | 태그 상태가 바뀌는 순간 (예: normal → alarm) |
| **데드밴드** | 경보가 풀리려면 기준에서 더 물러나야 하는 폭 |
| **히스테리시스** | 켜지는 기준과 꺼지는 기준을 달리해 깜빡임을 막는 방식 |
| **쿨다운** | 같은 알람 규칙이 다시 실행되지 않는 시간 |
| **웹훅** | 이벤트가 생기면 지정 주소로 HTTP 요청을 보내 알리는 방식 |
| **인터락** | 위험 상황에서 설비 운전을 막는 연동 신호 |
| **품질** | 값을 믿을 수 있는 정도 (정상 · 갱신 중단 · 미연결 · 불량) |
| **데이터셋 프로파일** | 기기 · 포인트 · 관계 · 샘플 태그 묶음 (factory · water · building · blank) |
| **디지털 트윈** | 실제 설비 배치를 3D 로 옮겨 상태를 보여 주는 화면 |

## 기본값과 한계값

| 항목 | 값 |
|---|---|
| 화면 갱신 주기 | 0.3초 |
| 온라인 판정 시간 | 8초 (Modbus 폴링 중: max(8초, 폴링 주기 × 3)) |
| 시뮬레이터 송신 간격 | 기기마다 차례로 0.45초 |
| 슬레이브 주소 | 1~247 |
| 포인트 위치 | 시작 바이트 + 길이 ≤ 255 |
| Modbus 1회 읽기 | 레지스터(03 · 04) 최대 125개, 코일·입력(01 · 02) 최대 2000개 |
| Modbus 시작 주소 | 0~65535 |
| 통신 속도 | 1200~4,000,000 bps |
| 폴링 주기 | 50~600,000 ms (기본 1000) |
| 응답 타임아웃 | 10~30,000 ms (기본 500) |
| 프레임 타임아웃 (FieldMon 프레임) | 1~10,000 ms (기본 50) |
| 관계 해제 여유 | 임계값의 3% (최소 0.5) |
| 수식 길이 | 512자 |
| 웹훅 타임아웃 | 5초 |
| 알람 규칙 쿨다운 기본값 | 60초 |
| 수신 로그 보관 | 최근 약 1,000건 |
| 태그 · 알람 · 액션 이력 보관 | 7일 (`FIELDMON_TAG_HISTORY_DAYS`) |
| Raw Hex 콘솔 | 최대 300줄 |

## 바이트 순서 참조표

같은 값이 바이트 순서마다 어떻게 보내지는지 보여 줍니다. 바이트 테스터로 장비 값을 점검할 때 비교용으로 쓰세요.

| 값 | `ABCD` | `CDAB` | `BADC` | `DCBA` |
|---|---|---|---|---|
| UINT32 `0x11223344` (287454020) | `11 22 33 44` | `33 44 11 22` | `22 11 44 33` | `44 33 22 11` |
| FLOAT32 `123.456` | `42 F6 E9 79` | `E9 79 42 F6` | `F6 42 79 E9` | `79 E9 F6 42` |
| UINT16 `0x0102` (258) | `01 02` | `01 02` | `02 01` | `02 01` |

## Modbus 기능 코드

| 코드 | 이름 | 데이터 | 사양서 주소 |
|---|---|---|---|
| 01 | Read Coils | 비트 | 0xxxx |
| 02 | Read Discrete Inputs | 비트 | 1xxxx |
| 03 | Read Holding Registers | 16비트 워드 | 4xxxx |
| 04 | Read Input Registers | 16비트 워드 | 3xxxx |

FieldMon 은 현재 **읽기** 기능 코드만 사용합니다. 장비에 값을 쓰는 기능(05 · 06 · 16)은 지원하지 않습니다.

## Modbus 예외 코드

| 코드 | 뜻 |
|---|---|
| 0x01 | 지원하지 않는 기능 코드 (Illegal Function) |
| 0x02 | 잘못된 데이터 주소 (Illegal Data Address) |
| 0x03 | 잘못된 데이터 값 (Illegal Data Value) |
| 0x04 | 슬레이브 장치 오류 (Slave Device Failure) |
| 0x05 | 처리 중 (Acknowledge) |
| 0x06 | 슬레이브 사용 중 (Slave Device Busy) |
| 0x0A | 게이트웨이 경로 없음 (Gateway Path Unavailable) |
| 0x0B | 게이트웨이 대상 무응답 (Gateway Target Failed to Respond) |

조치 방법은 [문제 해결](13-troubleshooting.md#modbus-예외-응답이-온다)에 있습니다.

## API 요약 (연동 담당자용)

FieldMon 의 모든 기능은 REST API 로도 쓸 수 있습니다. 주소는 Docker 기준 `http://서버주소:8080/api/…`, 직접 설치 기준 `http://서버주소:8710/api/…` 입니다.

| 용도 | 요청 |
|---|---|
| 상태 확인 | `GET /api/health` · `GET /api/stats` |
| 통신 설정 | `GET` · `PUT /api/serial/config`, 드라이버 상태 `GET /api/serial/status` |
| 시뮬레이터 | `POST /api/serial/simulator` `{"enabled": false}` |
| 기기 · 포인트 · 관계 | `/api/devices` · `/api/datapoints` · `/api/relations` (GET · POST, 개별 PUT · DELETE) |
| 태그 | `/api/tags` (GET · POST, 개별 PATCH · DELETE), 수동 값 `POST /api/tags/{id}/value` `{"value": 1}` |
| 태그 이력 · 통계 | `GET /api/tags/{id}/history?minutes=60` · `GET /api/tags/{id}/stats?window=3600s` |
| 알람 규칙 · 이력 | `/api/alarm-rules`, `GET /api/alarm-events`, `GET /api/alarm-actions` |
| 백업 | `GET /api/db/backup` |
| 실시간 스냅샷 | WebSocket `/ws/telemetry` (0.3초마다) |
| 운영 지표 | `GET /metrics` (Prometheus) |

전체 목록과 요청 · 응답 형식은 프로젝트의 `README.md` 6장(API 요약)과 `backend/README.md` 를 참고하세요.

## 키보드

| 키 | 동작 |
|---|---|
| <kbd>Esc</kbd> | 열린 창 닫기, 확대한 Raw Hex 콘솔 복원 |
| <kbd>Enter</kbd> | 수동 태그 **값 설정** 적용 |
| <kbd>/</kbd> | (이 설명서 사이트) 검색창으로 이동 |
