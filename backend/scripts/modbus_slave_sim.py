"""가상 Modbus TCP 슬레이브 — 하드웨어 없이 FieldMon 의 Modbus 수신을 시험한다.

FieldMon REST API 에서 현재 기기·포인트 정의를 읽어, 각 기기를 unit id(= 슬레이브 주소)로
응답하는 Modbus TCP 게이트웨이를 흉내 낸다. 값은 활성 데이터셋의 파형(없으면 알람 범위
안의 사인파)으로 만들고, **각 포인트의 byte_order / bit_index 대로 인코딩**해서
기기의 mb_function · mb_start 위치에 올린다. 설정을 바꾸면 몇 초 안에 따라간다.

사용법
------
    # 1) FieldMon 백엔드 실행 (기본 127.0.0.1:8710)
    # 2) 가상 슬레이브 실행
    python scripts/modbus_slave_sim.py --port 5020
    # 3) FieldMon 을 Modbus TCP 로 전환 (Tab 5 에서 해도 된다)
    curl -X PUT localhost:8710/api/serial/config -H 'Content-Type: application/json' \\
         -d '{"protocol":"modbus_tcp","tcp_host":"127.0.0.1","tcp_port":5020}'
    curl -X POST localhost:8710/api/serial/simulator -H 'Content-Type: application/json' \\
         -d '{"enabled":false}'

Docker 로 띄운 FieldMon 에서 호스트의 이 스크립트에 붙으려면 tcp_host 를
``host.docker.internal`` 로 지정한다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import datasets as datasets_mod  # noqa: E402
from app import engine  # noqa: E402
from app.drivers import modbus  # noqa: E402
from app.drivers.modbus_slave import ModbusSlaveModel  # noqa: E402


def fetch(api: str, path: str):
    with urllib.request.urlopen(api.rstrip("/") + path, timeout=5) as resp:
        return json.loads(resp.read())


def fallback_value(p: dict, t: float) -> float:
    """파형 정의가 없는 포인트 — 알람 범위 중간에서 출렁이는 값, 비트는 20초 주기 0/1."""
    if p.get("bit_index") is not None or p["data_type"] == "BIT":
        return (1.0 if math.sin(2 * math.pi * t / 20.0 + p["id"]) > 0 else 0.0) * (p.get("scale") or 1.0)
    lo = p["alarm_min"] if p["alarm_min"] is not None else 0.0
    hi = p["alarm_max"] if p["alarm_max"] is not None else lo + 100.0
    if hi <= lo:
        hi = lo + 1.0
    return (lo + hi) / 2 + (hi - lo) * 0.25 * math.sin(2 * math.pi * t / 30.0 + p["id"])


class Mirror:
    def __init__(self, api: str):
        self.api = api
        self.devices: list[dict] = []
        self.points: dict[int, list[dict]] = {}
        self.waves = {}

    def reload(self) -> None:
        self.devices = fetch(self.api, "/api/devices")["devices"]
        pts = fetch(self.api, "/api/datapoints")["data_points"]
        self.points = {}
        for p in pts:
            self.points.setdefault(p["device_id"], []).append(p)
        current = next((d["id"] for d in fetch(self.api, "/api/datasets") if d.get("current")), None)
        ds = datasets_mod.get_dataset(current) if current else None
        self.waves = ds.wave_table if ds else {}

    def fill(self, model: ModbusSlaveModel) -> None:
        t = time.time()
        model.units.clear()
        for d in self.devices:
            pts = self.points.get(d["id"], [])
            if not pts:
                continue
            slave = d["slave_address"]

            def value_of(p, slave=slave):
                w = self.waves.get((slave, p["name"]))
                return w.sample(t) if w else fallback_value(p, t)

            payload = engine.assemble_payload(pts, value_of)
            fc = d.get("mb_function") or 3
            start = d.get("mb_start") or 0
            if fc in modbus.BIT_FUNCTIONS:
                model.set_packed_bits(slave, fc, start, payload)
            else:
                model.set_bytes(slave, fc, start, payload + b"\x00" * (len(payload) % 2))


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default="http://127.0.0.1:8710", help="FieldMon 백엔드 주소")
    ap.add_argument("--host", default="0.0.0.0", help="Modbus TCP 바인드 주소")
    ap.add_argument("--port", type=int, default=5020, help="Modbus TCP 포트 (502 는 관리자 권한 필요)")
    ap.add_argument("--interval", type=float, default=0.5, help="값 갱신 주기(초)")
    ap.add_argument("--reload", type=float, default=3.0, help="FieldMon 설정 다시 읽는 주기(초)")
    args = ap.parse_args()

    mirror = Mirror(args.api)
    mirror.reload()
    model = ModbusSlaveModel()
    mirror.fill(model)
    server = await model.serve_tcp(args.host, args.port)
    units = ", ".join(str(d["slave_address"]) for d in mirror.devices if mirror.points.get(d["id"]))
    print(f"[modbus-sim] Modbus TCP {args.host}:{args.port} — unit {units or '(없음)'}", flush=True)
    print(f"[modbus-sim] FieldMon {args.api} 의 기기/포인트 정의를 {args.reload:g}초마다 따라갑니다", flush=True)

    last_reload = time.monotonic()
    async with server:
        while True:
            await asyncio.sleep(args.interval)
            if time.monotonic() - last_reload >= args.reload:
                try:
                    mirror.reload()
                except Exception as exc:  # 백엔드 재시작 중 등 — 다음 주기에 다시 시도
                    print(f"[modbus-sim] 설정 갱신 실패: {exc}", flush=True)
                last_reload = time.monotonic()
            mirror.fill(model)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
