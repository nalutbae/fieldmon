---
title: 12. 운영과 유지보수
nav: 12. 운영과 유지보수
group: 현장 적용
description: 일상 점검, 백업과 복원, 데이터 보관, 관측성 대시보드, 환경변수, 보안 수칙
---

# 12. 운영과 유지보수

## 일상 점검

| 주기 | 점검 | 어디서 |
|---|---|---|
| 교대마다 | 모든 기기 온라인, 경보 기기 확인 | 라이브 모니터 · 3D 트윈 |
| 교대마다 | `갱신 중단` · `미연결` 태그가 없는지 | 태그 |
| 매일 | 드라이버 상태의 실패 · 타임아웃이 늘고 있지 않은지 | Settings → 드라이버 상태 |
| 매일 | 알람 액션의 실패(`error`) 기록 | 알람 액션 → 액션 이력 |
| 매주 | DB 백업 | Settings → DB 관리 (또는 자동 백업) |
| 설정 변경 전 | DB 백업 | 〃 |

## 백업과 복원

### 백업

- **화면에서** — Settings → DB 관리 → **백업 파일 다운로드**. 서버를 멈추지 않아도 일관된 파일을 받습니다.
- **자동으로** — 백업 주소를 주기적으로 내려받도록 예약합니다.

```bash
# Linux cron 예: 매일 02:00, 날짜별 파일로 보관
0 2 * * * curl -sf -o /backup/fieldmon-$(date +\%Y\%m\%d).db http://서버주소:8080/api/db/backup
```

```powershell
# Windows 작업 스케줄러에 등록할 PowerShell 한 줄
Invoke-WebRequest -Uri http://서버주소:8080/api/db/backup -OutFile "D:\backup\fieldmon-$(Get-Date -Format yyyyMMdd).db"
```

직접 설치(B)로 실행 중이면 주소의 포트는 `8710` 입니다.

### 복원

!!! warning "복원은 현재 DB 를 덮어씁니다"
    복원하기 전에 지금 DB 도 백업해 두세요. 복원은 **서버를 멈춘 상태** 에서 해야 합니다.

**직접 설치(B)**

1. 서버(uvicorn)를 멈춥니다.
2. `backend/data/` 에서 `fieldmon.db` 를 백업 파일로 바꾸고, 같은 폴더의 `fieldmon.db-wal` · `fieldmon.db-shm` 이 있으면 지웁니다.
3. 서버를 다시 시작합니다.

**Docker(A)**

```bash
docker compose stop backend
docker run --rm -v fieldmon_fieldmon-data:/data -v "$PWD":/restore alpine sh -c \
  "cp /restore/fieldmon-backup.db /data/fieldmon.db && rm -f /data/fieldmon.db-wal /data/fieldmon.db-shm && chown 10001 /data/fieldmon.db"
docker compose start backend
```

`fieldmon-backup.db` 는 현재 폴더에 둔 백업 파일 이름으로 바꿉니다. 볼륨 이름은 `docker volume ls` 로 확인할 수 있습니다.

!!! note "`-wal` · `-shm` 파일은 무엇인가요?"
    FieldMon 은 DB 를 WAL 모드로 씁니다. 실행 중에는 최근 변경이 `fieldmon.db-wal` 에 먼저 기록됩니다.
    복원할 때 옛 `-wal` 파일이 남아 있으면 새 DB 에 섞여 들어가므로 반드시 지웁니다.

## 데이터 보관 기간

| 데이터 | 보관 | 바꾸는 법 |
|---|---|---|
| 설정 · 기기 · 포인트 · 관계 · 태그 · 알람 규칙 | 지우기 전까지 | — |
| 수신 로그 (원시 프레임) | 최근 약 1,000건 | — |
| 태그 이력 | 7일 | `FIELDMON_TAG_HISTORY_DAYS` |
| 알람 이력 · 액션 이력 | 7일 | `FIELDMON_TAG_HISTORY_DAYS` |

오래된 이력은 1시간마다 자동으로 지워집니다. 태그 이력은 포인트 태그가 값을 받을 때마다 쌓이므로, 태그가 많고 보관 기간이 길수록 DB 가 커집니다.
예: 1초에 한 번 갱신되는 태그 50개를 30일 보관하면 약 1억 3천만 건이 되므로, 장기 보관이 필요하면 보관 기간을 늘리기보다
Grafana · 외부 이력 시스템으로 옮기는 것을 권장합니다.

## 관측성 대시보드

Docker 로 실행하면 Grafana · Prometheus · Loki 가 함께 실행됩니다.

- **Grafana** `http://서버주소:3000` — 처음 계정 `admin` / `admin`. **FieldMon → FieldMon Overview** 대시보드에 초당 패킷, 경보 기기 수, 활성 관계, 연결 상태, 프레임 로그가 있습니다.
- **Prometheus 지표** (백엔드 `/metrics`)

| 지표 | 내용 |
|---|---|
| `fieldmon_packets_total{device,slave}` | 기기별 누적 수신 |
| `fieldmon_packet_errors_total{reason}` | 실패 누적 — `parse_error` · `unknown_slave` · `timeout` · `modbus_exception` · `bad_response` · `connect_error` |
| `fieldmon_alarms_active{device}` | 기기별 경보 포인트 수 |
| `fieldmon_device_online{device}` | 기기 온라인 1/0 |
| `fieldmon_relations_active` | 활성 관계 수 |
| `fieldmon_simulator_enabled` · `fieldmon_serial_connected` | 시뮬레이터 · 통신 연결 상태 |

- **Loki 로그 검색** (Grafana → Explore → Loki)

```text
{job="fieldmon"} |= "베어링"                     ← 특정 이름이 들어간 프레임
{job="fieldmon"} | json | crc_ok="false"         ← CRC 오류 프레임만
```

## 환경변수

| 변수 | 기본값 | 설명 |
|---|---|---|
| `FIELDMON_DATA_DIR` | `backend/data` (Docker: `/data`) | DB 파일 폴더 |
| `FIELDMON_SEED_DATASET` | `factory` | 빈 DB 로 처음 시작할 때 심을 데이터셋 |
| `FIELDMON_SERIAL_PORT` | (없음) | 지정하면 화면에서 설정한 시리얼 포트 대신 이 포트를 씀 (Docker 장치 연결용) |
| `FIELDMON_TAG_HISTORY_DAYS` | `7` | 태그 · 알람 · 액션 이력 보관 일수 |
| `FIELDMON_LOG_FRAMES` | `1` | `0` 이면 프레임 로그(Loki 용) 출력 끔 |
| `FIELDMON_LOG_FRAME_SAMPLE` | `1` | N 이면 프레임 N개 중 1개만 로그 (로그량 줄이기) |
| `SERIAL_DEVICE` | `/dev/ttyUSB0` | Docker 하드웨어 오버레이에서 넘길 시리얼 장치 |
| `GRAFANA_ADMIN_USER` · `GRAFANA_ADMIN_PASSWORD` | `admin` · `admin` | Grafana 관리자 계정 (Docker) |
| `VITE_WS_URL` | (자동) | 화면을 빌드할 때 실시간 연결 주소를 따로 지정 |

Docker 에서는 `docker-compose.yml` 의 `environment:` 에, 직접 설치에서는 서버 실행 전에 셸에서 지정합니다.

## 보안 수칙

!!! danger "FieldMon 에는 로그인 기능이 없습니다"
    화면에 접속할 수 있는 사람은 누구나 통신 설정을 바꾸고, 알람 규칙을 만들고, DB 를 초기화할 수 있습니다.

- 서버는 **설비망 · 사내망** 처럼 신뢰할 수 있는 네트워크에만 두고, 인터넷에 직접 노출하지 않습니다.
- 원격 접속이 필요하면 VPN 을 쓰거나, 인증을 거는 리버스 프록시(nginx basic auth, SSO 프록시 등) 뒤에 둡니다.
- Grafana 기본 비밀번호(`admin`)는 첫 로그인 때 바꾸거나 `GRAFANA_ADMIN_PASSWORD` 로 지정합니다.
- 알람 웹훅 주소는 신뢰할 수 있는 사내 시스템으로 제한합니다. 웹훅에는 태그 이름과 값이 담겨 나갑니다.
- 로그(Loki)에는 기기 이름 · 주소 · 원시 바이트 · 값만 기록되며 계정 정보는 남지 않습니다.

## 시간

화면과 이력의 시각은 **서버 PC 의 현지 시각** 입니다. 서버 시계가 틀리면 이력 · 트렌드 · 알람 시각이 모두 틀리므로 NTP 로 시각을 맞춰 두세요.
