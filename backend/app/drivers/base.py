"""I/O 드라이버 공통 타입.

FieldMon 의 수신 파이프라인은 드라이버와 무관하다. 드라이버는 둘 중 하나로 데이터를 넘긴다.

- **수동 프레임 드라이버** (``fieldmon``): 버스에 흘러오는 프레임을 그대로 넘긴다
  → ``hooks.on_frame(frame)`` → 앱이 파싱·검증한다.
- **폴링 마스터** (``modbus_rtu`` / ``modbus_tcp``): ``hooks.poll_plan()`` 이 돌려주는
  요청 목록을 주기적으로 보내고, 검증된 응답의 데이터 영역을 넘긴다
  → ``hooks.on_response(slave, data, raw_adu, protocol)``.

두 경로 모두 결국 같은 ``process_payload()`` 로 들어가므로 디코딩·알람·관계·태그·
WS 방송은 프로토콜과 상관없이 동일하게 동작한다.

드라이버 인터페이스 (duck typing)
-------------------------------
- ``protocol: str``
- ``async start(cfg: dict, hooks: DriverHooks)`` — 이미 떠 있으면 재시작
- ``async stop()``
- ``as_dict() -> dict`` — 상태 (WS 스냅샷 ``serial`` / ``GET /api/serial/status``)
- ``status: str`` — stopped | connecting | connected | error
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable


@dataclass(frozen=True)
class PollRequest:
    """폴링 1건 — 기기 1대의 연속 주소 블록 읽기."""
    slave: int
    function: int
    start: int
    count: int


@dataclass
class DriverHooks:
    #: 수동 프레임 드라이버용: 원시 프레임 → (성공 여부, 사유)
    on_frame: Callable[[bytes], Awaitable[tuple[bool, str]]] | None = None
    #: 폴링 마스터용: (slave, 데이터 영역, 원시 응답 ADU, 프로토콜) → (성공 여부, 사유)
    on_response: Callable[[int, bytes, bytes, str], Awaitable[tuple[bool, str]]] | None = None
    #: 폴링 마스터용: 이번 주기에 보낼 요청 목록 (기기 추가·삭제가 즉시 반영되도록 매 주기 호출)
    poll_plan: Callable[[], list[PollRequest]] | None = None
    #: 실패 사유 집계 (Prometheus fieldmon_packet_errors_total{reason})
    on_error: Callable[[str], None] | None = None
