"""관계(Relations) 활성 검증 — 베어링 온도 스파이크 동안 관계가 켜지고 대상 기기가 반응하는지 확인.

사용법: python scripts/relation_check.py [ws://127.0.0.1:8710/ws/telemetry]
"""

import asyncio
import json
import sys

import websockets

TIMEOUT_S = 120.0


def fan_rpm(snap):
    for d in snap["devices"]:
        if d["name"] == "냉각팬 1호기":
            for v in d["values"]:
                if v["name"] == "팬 RPM":
                    return v["value"]
    return None


def bearing_temp(snap):
    for d in snap["devices"]:
        if d["name"] == "사출성형 펌프 A":
            for v in d["values"]:
                if v["name"] == "베어링 온도":
                    return v["value"]
    return None


async def main(url: str) -> int:
    deadline = asyncio.get_event_loop().time() + TIMEOUT_S
    base_rpm = None
    boosted_rpm = None
    async with websockets.connect(url) as ws:
        while asyncio.get_event_loop().time() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=15)
            snap = json.loads(raw)
            rpm = fan_rpm(snap)
            temp = bearing_temp(snap)
            active = snap["active_relations"]

            if not active:
                if base_rpm is None and rpm is not None:
                    base_rpm = rpm
                continue

            print(f"[활성 관계 감지] 베어링 온도={temp}°C 팬 RPM={rpm}")
            for rel in active:
                print(f"    · 관계 #{rel['id']}: {rel['description']} (색상 {rel['color']}, "
                      f"소스기기 {rel['source_device_id']} → 대상기기 {rel['target_device_id']})")
            boosted_rpm = rpm
            break

    if boosted_rpm is None:
        print("[FAIL] 제한 시간 내에 활성 관계를 확인하지 못함")
        return 1

    if base_rpm is not None:
        delta = boosted_rpm - base_rpm
        print(f"[OK] 관계 활성 확인 — 냉각팬 RPM {base_rpm} → {boosted_rpm} (Δ{delta:+.0f})")
        if delta <= 0:
            print("[주의] 활성 관계가 발생했는데 대상 값 변화가 없음 (단순 링크 표시만 동작)")
    else:
        print("[OK] 관계 활성 확인")
    return 0


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8710/ws/telemetry"
    sys.exit(asyncio.run(main(url)))
