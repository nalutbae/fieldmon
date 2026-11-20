"""WebSocket 스냅샷 수신 검증 — /ws/telemetry 에 연결해 스냅샷을 받아 필드를 확인한다.

사용법: python scripts/ws_check.py [ws://127.0.0.1:8710/ws/telemetry] [개수]
종료 코드 0 = 정상 수신, 1 = 실패
"""

import asyncio
import json
import sys

import websockets

REQUIRED_TOP = ("type", "ts", "devices", "active_relations", "packets", "total_packets", "simulator", "uptime_s")
REQUIRED_DEV = ("id", "slave_address", "name", "description", "pos_x", "pos_y", "pos_z",
                "mesh_id", "online", "last_seen", "values", "alarms")
REQUIRED_VAL = ("point_id", "name", "value", "unit", "alarm", "min", "max")


async def main(url: str, count: int) -> int:
    received = 0
    async with websockets.connect(url) as ws:
        while received < count:
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            snap = json.loads(raw)
            received += 1

            missing = [k for k in REQUIRED_TOP if k not in snap]
            if missing:
                print(f"[FAIL] 스냅샷에 필수 키 없음: {missing}")
                return 1
            if snap["type"] != "snapshot":
                print(f"[FAIL] type이 'snapshot'이 아님: {snap['type']!r}")
                return 1
            if not snap["devices"]:
                print("[FAIL] devices가 비어 있음")
                return 1

            dev_missing = [k for k in REQUIRED_DEV if k not in snap["devices"][0]]
            if dev_missing:
                print(f"[FAIL] device에 필수 키 없음: {dev_missing}")
                return 1

            online = [d for d in snap["devices"] if d["online"]]
            with_values = [d for d in snap["devices"] if d["values"]]
            val_missing = []
            for d in with_values:
                val_missing += [k for k in REQUIRED_VAL if k not in d["values"][0]]
            if val_missing:
                print(f"[FAIL] value에 필수 키 없음: {set(val_missing)}")
                return 1

            # JSON 직렬화 가능한 값만 있는지 (NaN/Infinity 는 프런트 JSON.parse 를 깨뜨린다)
            json.dumps(snap, allow_nan=False)

            print(f"[스냅샷 #{received}] ts={snap['ts']:.3f} total_packets={snap['total_packets']} "
                  f"devices={len(snap['devices'])} online={len(online)} "
                  f"active_relations={len(snap['active_relations'])} packets={len(snap['packets'])} "
                  f"simulator={snap['simulator']} uptime={snap['uptime_s']}s")

            if received == 1:
                for d in snap["devices"][:3]:
                    vals = ", ".join(f"{v['name']}={v['value']}{v['unit']}"
                                     + (f" alarm={v['alarm']}" if v["alarm"] else "") for v in d["values"])
                    print(f"    · {d['name']} (slave {d['slave_address']}) online={d['online']} alarms={d['alarms']} :: {vals}")
                if snap["packets"]:
                    p = snap["packets"][0]
                    print(f"    · 최근 패킷: {p['device']} slave={p['slave']} hex={p['hex']}")
                    print(f"                요약: {p['summary']}")
                for rel in snap["active_relations"]:
                    print(f"    · 활성 관계 #{rel['id']}: {rel['description']} (색상 {rel['color']})")

    print(f"[OK] WebSocket 스냅샷 {received}건 정상 수신 — 필드 검증 통과")
    return 0


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8710/ws/telemetry"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    sys.exit(asyncio.run(main(url, n)))
