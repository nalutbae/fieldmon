"""관계 전환(토글) 원인 추적 — 전환 시점에 어떤 소스 기기 값이 움직였는지 기록한다.

사용법: python scripts/relation_trace.py [ws://127.0.0.1:8710/ws/telemetry] [초]
"""

import asyncio
import json
import sys
import time

import websockets

# 관계 시드 정의 (backend/app/db.py SEED_RELATIONS 와 동일)
SEED = {
    1: ("사출성형 펌프 A", "베어링 온도", 75.0, ">", "냉각팬 1호기", "팬 RPM"),
    2: ("공기 컴프레서 A", "토출 압력", 9.0, ">", "냉각팬 1호기", "팬 RPM"),
    3: ("보일러 본체", "드럼 온도", 175.0, ">", "사출성형 펌프 A", "토출 압력"),
    4: ("메인 배전반", "메인 전류", 420.0, ">", "자가용 발전기", "수전력"),
}


def source_value(snap, dev_name, pt_name):
    for d in snap["devices"]:
        if d["name"] == dev_name:
            for v in d["values"]:
                if v["name"] == pt_name:
                    return v["value"]
    return None


async def main(url: str, duration: float) -> int:
    deadline = time.time() + duration
    prev = None
    t0 = None
    events = []

    async with websockets.connect(url) as ws:
        while time.time() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            snap = json.loads(raw)
            if t0 is None:
                t0 = snap["ts"]
            ids = frozenset(r["id"] for r in snap.get("active_relations", []))
            if prev is not None and ids != prev:
                detail = {}
                for rid, (sdev, spt, th, op, tdev, tpt) in SEED.items():
                    detail[rid] = source_value(snap, sdev, spt)
                events.append((snap["ts"] - t0, sorted(ids), detail))
            prev = ids

    print(f"[트레이스] 전환 {len(events)}건")
    for t, ids, detail in events:
        vals = " ".join(f"r{rid}={v}" for rid, v in sorted(detail.items()))
        print(f"    t+{t:6.2f}s  active={ids}  {vals}")
    return 0


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8710/ws/telemetry"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 90.0
    sys.exit(asyncio.run(main(url, dur)))
