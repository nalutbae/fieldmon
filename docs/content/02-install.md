---
title: 2. 설치와 실행
nav: 2. 설치와 실행
group: 시작하기
description: Docker 또는 직접 설치로 FieldMon 을 실행하고 접속하는 방법
---

# 2. 설치와 실행

FieldMon 은 **서버(백엔드)** 와 **화면(프런트엔드)** 두 부분으로 이루어집니다. 설치 방법은 두 가지입니다.

| 방법 | 이럴 때 권장 | 접속 주소 |
|---|---|---|
| **A. Docker** | 대부분의 경우. 명령 한 줄로 서버·화면·관측성 도구까지 함께 실행 | `http://서버주소:8080` |
| **B. 직접 설치** | Docker 를 쓸 수 없거나, Windows/macOS 에서 USB-RS485 어댑터를 써야 할 때 | `http://localhost:5173` (개발 모드) |

## 준비물

| 항목 | A. Docker | B. 직접 설치 |
|---|---|---|
| 운영체제 | Linux · Windows · macOS | Linux · Windows · macOS |
| 필요한 프로그램 | Docker Engine 또는 Docker Desktop (Compose v2 포함) | Python **3.13 이상**, Node.js **20 이상** (22 LTS 권장) |
| 브라우저 | 최신 Chrome · Edge · Firefox · Safari (3D 화면은 WebGL 필요) | 동일 |
| 디스크 | 이미지 포함 약 2 GB | 약 1 GB |

!!! note "현장 장비가 없어도 됩니다"
    처음 실행하면 **시뮬레이터가 켜진 상태**로 시작하고, 공장 설비 10대(포인트 22개, 관계 4건)의 예제 데이터가 들어 있습니다.
    장비를 연결하기 전에 모든 화면을 먼저 익혀 볼 수 있습니다.

## A. Docker 로 실행 (권장)

프로젝트 폴더(예: `fieldmon/`)에서 실행합니다.

```bash
docker compose up --build -d      # 처음 실행 — 이미지를 만들고 백그라운드로 시작
```

1~3분 뒤 브라우저에서 **`http://localhost:8080`** 을 엽니다. 다른 PC 에서는 `http://서버IP:8080` 으로 접속합니다.

함께 실행되는 서비스는 다음과 같습니다.

| 서비스 | 주소 | 용도 |
|---|---|---|
| FieldMon 화면 | `http://localhost:8080` | 이 설명서에서 다루는 웹 화면 |
| Grafana | `http://localhost:3000` | 운영 대시보드 (처음 계정 `admin` / `admin`) |
| Prometheus | `http://localhost:9090` | 지표 수집 |
| Loki | `http://localhost:3100` | 프레임 로그 저장·검색 |

자주 쓰는 명령:

```bash
docker compose ps                 # 상태 확인
docker compose logs -f backend    # 서버 로그 보기
docker compose down               # 중지 (데이터 유지)
docker compose up -d              # 다시 시작
docker compose down -v            # 중지 + 데이터 전체 삭제 (DB 초기화)
```

!!! warning "`down -v` 는 데이터를 지웁니다"
    `-v` 옵션은 DB 가 저장된 볼륨(`fieldmon-data`)까지 삭제합니다. 운영 중인 서버에서는 먼저
    [DB 백업](10-settings.md#db-관리)을 받아 두세요.

### Docker 에서 RS-485 어댑터 쓰기 (Linux)

USB-RS485 변환기를 컨테이너에 연결하려면 하드웨어 오버레이 파일을 함께 지정합니다.

```bash
ls /dev/ttyUSB*                            # 변환기 장치 이름 확인 (보통 /dev/ttyUSB0)
sudo usermod -aG dialout $USER             # 시리얼 권한 (한 번만, 다시 로그인 필요)
export SERIAL_DEVICE=/dev/ttyUSB0
docker compose -f docker-compose.yml -f docker-compose.hardware.yml up --build -d
```

!!! note "Windows · macOS 의 Docker Desktop"
    Docker Desktop 은 USB 시리얼 장치를 컨테이너로 넘기지 못합니다. RS-485 · Modbus RTU 장비를 직접 연결해야 하면
    **B. 직접 설치** 로 서버를 실행하세요. **Modbus TCP 장비는 네트워크로 연결하므로 Docker 에서도 그대로 됩니다.**

## B. 직접 설치

### 1) 서버(백엔드)

Linux / macOS:

```bash
cd fieldmon/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8710
```

Windows (PowerShell):

```powershell
cd fieldmon\backend
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8710
```

정상이면 `http://127.0.0.1:8710/api/health` 가 `{"ok":true,...}` 를 돌려줍니다.

### 2) 화면(프런트엔드)

새 터미널에서:

```bash
cd fieldmon/frontend
npm install
npm run dev
```

브라우저에서 **`http://localhost:5173`** 을 엽니다. 화면 서버가 `/api` 와 `/ws` 요청을 백엔드(8710)로 전달합니다.

!!! tip "`localhost` 로 접속하세요"
    개발 서버는 `localhost` 로 열립니다. `127.0.0.1:5173` 으로는 접속되지 않을 수 있습니다.

### 다른 PC 에서 접속하게 하려면

- 백엔드를 `--host 0.0.0.0` 으로, 화면을 `npm run dev -- --host` 로 실행합니다.
- 상시 운영이라면 `npm run build` 로 만든 `frontend/dist/` 를 nginx 같은 웹 서버로 제공하고 `/api` · `/ws` 를 백엔드로 넘기는 구성을 권장합니다. Docker 구성(A)이 바로 이 방식입니다.

!!! danger "접근 제어"
    FieldMon 에는 아직 로그인 기능이 없습니다. 접속할 수 있는 사람은 누구나 설정을 바꾸고 DB 를 초기화할 수 있습니다.
    **설비망·사내망 같은 신뢰할 수 있는 네트워크에서만** 열고, 외부에 노출해야 하면 인증이 있는 리버스 프록시나 VPN 뒤에 두세요.

## 처음 접속했을 때

![처음 접속한 화면](assets/img/monitor.png)
*처음 실행하면 시뮬레이터가 공장 설비 10대의 값을 보내고 있습니다.*

- 상단 상태 바의 **TELEMETRY LINK** 가 `연결됨`, 오른쪽 **SIMULATOR** 가 `가동 중` 이면 정상입니다.
- 기기 카드 10개가 약 5초 안에 모두 초록색(온라인)으로 바뀝니다.
- 이제 [빠른 시작](03-quickstart.md)을 따라 해 보세요.

## 데이터는 어디에 저장되나요?

| 실행 방법 | 저장 위치 |
|---|---|
| Docker | 볼륨 `fieldmon-data` (컨테이너 안 `/data/fieldmon.db`) |
| 직접 설치 | `backend/data/fieldmon.db` (환경변수 `FIELDMON_DATA_DIR` 로 바꿀 수 있음) |

설정 · 기기 · 포인트 · 관계 · 태그 · 알람 규칙과 수신 이력이 모두 이 파일 하나에 들어 있습니다.
시뮬레이터 ON/OFF 와 통신 설정도 저장되므로 서버를 다시 켜도 마지막 상태로 돌아옵니다.

## 업데이트

1. [DB 백업](10-settings.md#db-관리)을 받아 둡니다.
2. 새 버전 소스를 받습니다 (예: `git pull`).
3. Docker 는 `docker compose up --build -d`, 직접 설치는 `pip install -r requirements.txt` · `npm install` 후 다시 실행합니다.

DB 구조가 바뀐 버전이어도 서버가 시작할 때 **자동으로 변환(마이그레이션)** 합니다. 기존 데이터는 그대로 유지되고,
새로 생긴 설정은 기존 동작과 같은 값으로 채워집니다.

## 처음 실행할 데이터 고르기

비어 있는 DB 로 처음 시작할 때 심을 예제 데이터를 환경변수로 고를 수 있습니다.

| `FIELDMON_SEED_DATASET` | 내용 |
|---|---|
| `factory` (기본) | 공장 설비 10대 — 펌프 · 냉각팬 · 컴프레서 · 보일러 · 발전기 등 |
| `water` | 수처리장 10대 — 원수펌프 · 침전지 · 여과지 · 염소주입 등 |
| `building` | 스마트빌딩 10대 — 공조기 · 엘리베이터 · 냉동기 · 전력량계 등 |
| `blank` | 빈 DB — 실제 운영을 처음부터 시작할 때 |

이미 데이터가 있는 DB 에는 적용되지 않습니다. 실행 중 전환은 [데이터셋 프로파일](10-settings.md#데이터셋-프로파일)에서 합니다.
