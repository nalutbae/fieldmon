"""WS 프록시 스모크 테스트 — Vite dev(5173) → FastAPI(8710) 경로 검증.

用法: python3 scripts/ws_smoke.py [ws://host:port/ws/telemetry]

주의: 백엔드는 패킷을 0.45초마다 생성하고 스냅샷을 0.3초마다 방송한다.
두 주기가 어긋나므로 연속 스냅샷 2회의 total_packets 차이가 0일 수 있다.
따라서 "누적 증가"를 확인할 때 여러 스냅샷을 모아 합산해야 한다.
"""
import asyncio
import json
import sys

try:
    import websockets
except ImportError:
    print("SKIP: websockets 모듈 없음 — backend/.venv/bin/python 으로 실행할 것")
    sys.exit(0)

# 누적 증가를 확인할 때 수집할 스냅샷 수 (0.3초 * 8 ≈ 2.4초)
SAMPLES = 8


async def main(url: str) -> int:
    async with websockets.connect(url, open_timeout=10) as ws:
        first = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
        print("type          :", first.get("type"))
        print("devices       :", len(first.get("devices", [])))
        print("relations     :", len(first.get("active_relations", [])))
        print("packets       :", len(first.get("packets", [])))
        print("total_packets :", first.get("total_packets"))
        print("simulator     :", first.get("simulator"))
        print("uptime_s      :", first.get("uptime_s"))
        print("sample device :", json.dumps(first["devices"][0], ensure_ascii=False)[:400])
        print("sample packet :", json.dumps(first["packets"][0], ensure_ascii=False)[:250])

        assert first.get("type") == "snapshot", "type 이 'snapshot' 이 아님"
        assert first["devices"], "기기 목록이 비어 있음"
        assert first["packets"], "패킷 목록이 비어 있음"

        # 여러 스냅샷을 모아 누적 증가를 확인한다.
        last = first
        for _ in range(SAMPLES):
            last = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))

        delta = last["total_packets"] - first["total_packets"]
        print("snapshots     :", SAMPLES + 1)
        print("total delta   :", delta)
        assert delta > 0, "스트림 정지 — total_packets 가 증가하지 않음"

        online = sum(1 for d in first["devices"] if d["online"])
        alarms = sum(d["alarms"] for d in first["devices"])
        print("online/alarms :", online, "/", alarms)

    print("WS SMOKE OK")
    return 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "ws://localhost:5173/ws/telemetry"
    sys.exit(asyncio.run(main(target)))
