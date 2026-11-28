"""I/O 드라이버 레지스트리.

=============  ==================================  ===========================
 protocol       드라이버                             전송
=============  ==================================  ===========================
 fieldmon       SerialReader (수동 수신)             시리얼 — 7E…7E 자체 프레임
 modbus_rtu     ModbusRtuMaster (폴링 마스터)        시리얼 — Modbus RTU
 modbus_tcp     ModbusTcpMaster (폴링 마스터)        TCP — Modbus TCP (기본 502)
=============  ==================================  ===========================

새 프로토콜을 추가하려면 :mod:`app.drivers.base` 의 인터페이스를 구현하고
``DRIVERS`` 에 등록하면 된다. 수신 파이프라인(디코딩·알람·관계·태그)은 그대로 재사용된다.
"""

from __future__ import annotations

from ..serial_reader import SerialReader
from .base import DriverHooks, PollRequest
from .modbus_master import ModbusRtuMaster, ModbusTcpMaster

DRIVERS = {
    "fieldmon": SerialReader,
    "modbus_rtu": ModbusRtuMaster,
    "modbus_tcp": ModbusTcpMaster,
}

PROTOCOLS = tuple(DRIVERS)
DEFAULT_PROTOCOL = "fieldmon"

#: 폴링 마스터 프로토콜 (기기별 폴링 설정이 쓰인다)
POLLING_PROTOCOLS = ("modbus_rtu", "modbus_tcp")


def create_driver(protocol: str):
    try:
        return DRIVERS[protocol]()
    except KeyError:
        raise ValueError(f"지원하지 않는 프로토콜: {protocol} (사용 가능: {', '.join(PROTOCOLS)})")


__all__ = [
    "DEFAULT_PROTOCOL", "DRIVERS", "DriverHooks", "POLLING_PROTOCOLS", "PROTOCOLS",
    "PollRequest", "create_driver",
]
