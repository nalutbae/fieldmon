"""FieldMon 관측성 채널 — Prometheus 메트릭 + 구조화 프레임 로그.

이 모듈은 두 가지 관측성 수단을 제공한다.

1) Prometheus 지표 (``GET /metrics``)
   prometheus-client 레지스트리에 아래 메트릭을 노출한다. 값 갱신은
   app/main.py 의 ``process_frame()`` (패킷·에러·알람) 와
   ``build_snapshot()`` / ``/metrics`` 핸들러 (관계·온라인·시뮬레이터·시리얼)
   에서 호출된다.

   fieldmon_packets_total{device,slave}    수신 성공 프레임 누적 수 (counter)
   fieldmon_packet_errors_total{reason}     프레임 처리 실패 누적 수 (counter)
   fieldmon_alarms_active{device}           기기별 활성 알람 개수 (gauge)
   fieldmon_relations_active                현재 활성 관계 수 (gauge)
   fieldmon_device_online{device}           기기 온라인 여부 1/0 (gauge)
   fieldmon_simulator_enabled               시뮬레이터 동작 여부 1/0 (gauge)
   fieldmon_serial_connected                시리얼 연결 여부 1/0 (gauge)

   레지스트리를 따로 만들어 기본 레지스트리(프로세스/GC 메트릭)와 분리한다.
   앱이 테스트/개발 모드에서 여러 번 임포트되더라도 충돌하지 않고,
   FieldMon 지표만 깔끔하게 노출된다.

2) 구조화 프레임 로그 (logger ``fieldmon.frame``)
   수신 프레임 1개를 JSON 1줄로 출력한다. Promtail → Loki 로 바로 색인되므로
   ``{job="fieldmon"} |= "베어링"`` 같은 검색이 가능하다.

   환경변수
     FIELDMON_LOG_FRAMES        1(기본)/0 — 프레임 로그 on/off
     FIELDMON_LOG_FRAME_SAMPLE  N(기본 1) — N프레임당 1회만 로깅 (대량 출력 완화)

   보안: 로그에는 기기 이름·슬레이브 주소·원시 바이트·해석값만 담는다.
   계정·비밀키·토큰 같은 인증 정보는 절대 포함하지 않는다.
   (페이로드는 아래 고정 키(ts/slave/device/hex/summary/alarm/crc_ok)만으로
   만들어지므로 임의 필드가 섞여 들어갈 수 없다.)
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

from prometheus_client import CollectorRegistry, Counter, Gauge

# ------------------------------------------------------------------
# 환경변수 파싱
# ------------------------------------------------------------------

def _env_flag(name: str, default: bool) -> bool:
    """'1'/'true'/'yes'/'on' 계열을 참으로, 그 외를 거짓으로 해석한다."""
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on", "enable", "enabled")


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return max(minimum, int(raw.strip()))
    except ValueError:
        print(f"[metrics] {name} 값이 정수가 아니어서 기본값 {default}을 사용합니다: {raw!r}", flush=True)
        return default


# 프레임 로그 on/off (기본 on) / 샘플링 주기 (기본 전부 로깅)
LOG_FRAMES_ENABLED = _env_flag("FIELDMON_LOG_FRAMES", True)
LOG_FRAME_SAMPLE = _env_int("FIELDMON_LOG_FRAME_SAMPLE", 1, minimum=1)


# ------------------------------------------------------------------
# Prometheus 메트릭
# ------------------------------------------------------------------

# FieldMon 전용 레지스트리 (기본 REGISTRY와 분리)
REGISTRY = CollectorRegistry()

PACKETS_TOTAL = Counter(
    "fieldmon_packets_total",
    "수신에 성공한 프레임 누적 수",
    ["device", "slave"],
    registry=REGISTRY,
)
PACKET_ERRORS_TOTAL = Counter(
    "fieldmon_packet_errors_total",
    "프레임 처리 실패 누적 수",
    ["reason"],
    registry=REGISTRY,
)
ALARMS_ACTIVE = Gauge(
    "fieldmon_alarms_active",
    "기기별 활성 알람 개수",
    ["device"],
    registry=REGISTRY,
)
RELATIONS_ACTIVE = Gauge(
    "fieldmon_relations_active",
    "현재 활성 상태인 데이터 관계 수",
    registry=REGISTRY,
)
DEVICE_ONLINE = Gauge(
    "fieldmon_device_online",
    "기기 온라인 여부 (1=온라인, 0=오프라인)",
    ["device"],
    registry=REGISTRY,
)
SIMULATOR_ENABLED = Gauge(
    "fieldmon_simulator_enabled",
    "시뮬레이터 동작 여부 (1=ON, 0=OFF)",
    registry=REGISTRY,
)
SERIAL_CONNECTED = Gauge(
    "fieldmon_serial_connected",
    "실 시리얼 연결 여부 (1=연결됨, 0=연결 안 됨)",
    registry=REGISTRY,
)

# Prometheus 는 자식(시계열)이 하나도 없는 카운터를 아예 노출하지 않는다.
# 즉 에러가 한 번도 없었으면 fieldmon_packet_errors_total 이 통째로 사라져
# "에러율 그래프" 를 그릴 수 없다(대시보드에서도 No data).
# 알려진 사유로 0 값 자식을 미리 만들어 항상 노출되게 한다.
# (prometheus_client 의 labels() 호출만으로 0 값 자식이 등록된다)
for _reason in ("parse_error", "unknown_slave"):
    PACKET_ERRORS_TOTAL.labels(reason=_reason)


# ------------------------------------------------------------------
# 구조화 프레임 로그
# ------------------------------------------------------------------

FRAME_LOGGER = logging.getLogger("fieldmon.frame")


class _JsonLineFormatter(logging.Formatter):
    """record.payload 를 JSON 1줄로 직렬화하는 포매터.

    payload 가 없는 레코드는 기본 포매팅(예외 스택 포함)으로 되돌린다.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload = getattr(record, "payload", None)
        if payload is None:
            return super().format(record)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_frame_logging() -> None:
    """'fieldmon.frame' 로거에 stdout JSON 핸들러를 붙인다 (최초 1회)."""
    if FRAME_LOGGER.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonLineFormatter())
    FRAME_LOGGER.addHandler(handler)
    FRAME_LOGGER.setLevel(logging.INFO)
    # uvicorn 루트 로거로 전파하지 않는다 (우리 형식 1줄만 stdout으로 나가야 함)
    FRAME_LOGGER.propagate = False


configure_frame_logging()

# 샘플링 카운터 (asyncio 단일 스레드라 단순 증가로 충분)
_frame_counter = 0


def _now_iso() -> str:
    """UTC ISO8601 (밀리초) — Loki timestamp 파싱에 바로 쓰인다."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _should_log() -> bool:
    """샘플링 판정 — LOG_FRAME_SAMPLE 개마다 1건만 로깅."""
    global _frame_counter
    _frame_counter += 1
    return (_frame_counter % LOG_FRAME_SAMPLE) == 0


def log_frame(*, slave, device, hex_str: str, summary: str, alarm, crc_ok: bool) -> None:
    """정상 수신 프레임 1건을 JSON 1줄로 기록한다.

    로깅이 꺼져 있거나 샘플링 주기에 걸리지 않으면 아무것도 하지 않는다.
    """
    if not LOG_FRAMES_ENABLED:
        return
    if not _should_log():
        return
    FRAME_LOGGER.info(
        "frame",
        extra={
            "payload": {
                "ts": _now_iso(),
                "slave": slave,
                "device": device,
                "hex": hex_str,
                "summary": summary,
                "alarm": alarm,
                "crc_ok": crc_ok,
            }
        },
    )


def log_frame_error(*, raw_hex: str, reason: str, slave=None, crc_ok: bool = False) -> None:
    """파싱/처리 실패 프레임을 JSON 1줄로 기록한다 (crc_ok=false)."""
    if not LOG_FRAMES_ENABLED:
        return
    if not _should_log():
        return
    FRAME_LOGGER.info(
        "frame",
        extra={
            "payload": {
                "ts": _now_iso(),
                "slave": slave,
                "device": None,
                "hex": raw_hex,
                "summary": reason,
                "alarm": None,
                "crc_ok": crc_ok,
            }
        },
    )


# ------------------------------------------------------------------
# 메트릭 갱신 헬퍼 (main.py 에서 호출)
# ------------------------------------------------------------------

def record_packet(device: str, slave) -> None:
    """정상 수신 1건을 기록한다."""
    PACKETS_TOTAL.labels(device=str(device), slave=str(slave)).inc()


def record_error(reason: str) -> None:
    """처리 실패 1건을 기록한다. reason 은 카드inality 가 작은 고정 문자열이어야 한다."""
    PACKET_ERRORS_TOTAL.labels(reason=str(reason)).inc()


def set_alarms(device: str, count: int) -> None:
    """기기의 활성 알람 개수를 갱신한다."""
    ALARMS_ACTIVE.labels(device=str(device)).set(int(count))


def set_relations(count: int) -> None:
    """활성 관계 수를 갱신한다."""
    RELATIONS_ACTIVE.set(int(count))


def set_device_online(device: str, online: bool) -> None:
    """기기 온라인 여부를 갱신한다."""
    DEVICE_ONLINE.labels(device=str(device)).set(1 if online else 0)


def set_simulator(enabled: bool) -> None:
    """시뮬레이터 동작 여부를 갱신한다."""
    SIMULATOR_ENABLED.set(1 if enabled else 0)


def set_serial_connected(connected: bool) -> None:
    """시리얼 연결 여부를 갱신한다."""
    SERIAL_CONNECTED.set(1 if connected else 0)


def _gauge_label_values(gauge, label: str) -> set[str]:
    """게이지에 이미 등록된 자식(시계열)의 라벨 값 집합을 돌려준다."""
    out: set[str] = set()
    for metric in gauge.collect():
        for sample in metric.samples:
            if label in sample.labels:
                out.add(sample.labels[label])
    return out


def refresh_gauges(state: dict, online_timeout_s: float = 8.0) -> None:
    """앱 상태로부터 게이지(관계·온라인·알람·시뮬레이터·시리얼)를 갱신한다.

    ``state`` 는 app.main.STATE 형태의 dict. main 을 import 하지 않기 때문에
    순환 참조가 없다.

    Prometheus 는 5초마다 /metrics 를 긁으므로, 호출 시점에 값을 다시 계산해
    WS 클라이언트가 없을 때도(스냅샷을 만들지 않는 경우에도) 값이 최신이 되게 한다.
    """
    now = time.time()
    cache = state.get("cache") or {}
    latest = state.get("latest") or {}

    live_names: set[str] = set()
    for dev in cache.get("devices") or []:
        name = dev.get("name") or f"dev#{dev.get('id')}"
        live_names.add(name)
        live = latest.get(dev.get("id"))
        online = bool(live) and (now - live.get("last_seen", 0)) < online_timeout_s
        set_device_online(name, online)
        items = (live or {}).get("items") or []
        set_alarms(name, sum(1 for v in items if v.get("alarm")))

    # 삭제된 기기의 자식 시계열은 남아 있으면 안 된다
    # (cardinality 누수 + "존재하지 않는 기기가 오프라인" 오표시)
    for gauge in (DEVICE_ONLINE, ALARMS_ACTIVE):
        for stale in _gauge_label_values(gauge, "device") - live_names:
            gauge.remove(stale)

    set_relations(len(state.get("active_relations") or ()))

    simulator = state.get("simulator")
    set_simulator(bool(simulator is not None and getattr(simulator, "running", False)))

    reader = state.get("serial_reader")
    set_serial_connected(bool(reader is not None and getattr(reader, "status", "") == "connected"))
