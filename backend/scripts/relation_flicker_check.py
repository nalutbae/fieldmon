"""관계 활성 판정 플리커 측정 — active_relations 의 전환(토글) 빈도와 지속 시간을 관찰한다.

사용법: python scripts/relation_flicker_check.py [ws://127.0.0.1:8710/ws/telemetry] [초]
종료 코드 0 = 측정 완료, 1 = 실패
"""

import asyncio
import json
import sys
import time

import websockets


def source_values(snap):
    """관계별 소스 포인트의 현재값을 {relation_id: (설명, 값)} 로. """
    rels = snap.get("__relations__", [])
    return rels


async def main(url: str, duration: float) -> int:
    """duration 초 동안 스냅샷을 받아 관계 활성 집합의 전환을 기록한다."""
    deadline = time.time() + duration
    history = []          # (ts, frozenset(active ids))
    transitions = []      # (ts, on/off, relation ids)
    samples = 0
    prev = None

    async with websockets.connect(url) as ws:
        while time.time() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=10)
            except asyncio.TimeoutError:
                print("[FAIL] 스냅샷 수신 타임아웃")
                return 1
            snap = json.loads(raw)
            samples += 1
            ids = frozenset(r["id"] for r in snap.get("active_relations", []))
            ts = snap["ts"]
            history.append((ts, ids))
            if prev is not None and ids != prev:
                turned_on = sorted(ids - prev)
                turned_off = sorted(prev - ids)
                transitions.append((ts, turned_on, turned_off))
            prev = ids

    print(f"[측정] {samples}개 스냅샷 / {duration:.0f}초")
    print(f"[측정] 전환 횟수: {len(transitions)}")

    # 관계별 on/off 전환 횟수
    per_rel = {}
    for ts, on, off in transitions:
        for rid in on:
            per_rel.setdefault(rid, {"on": 0, "off": 0})["on"] += 1
        for rid in off:
            per_rel.setdefault(rid, {"on": 0, "off": 0})["off"] += 1
    for rid in sorted(per_rel):
        c = per_rel[rid]
        print(f"    · 관계 #{rid}: ON {c['on']}회 / OFF {c['off']}회")

    # 연속 on 구간(활성 지속) 길이 — 가장 짧은 구간이 플리커의 지표
    runs = []
    cur_start = None
    cur_ids = frozenset()
    for ts, ids in history:
        if ids != cur_ids:
            if cur_start is not None and cur_ids:
                runs.append((cur_start, ts, cur_ids))
            cur_start = ts
            cur_ids = ids
    if cur_start is not None and cur_ids:
        runs.append((cur_start, history[-1][0], cur_ids))

    short = [r for r in runs if (r[1] - r[0]) < 1.0]
    print(f"[측정] 활성 구간 {len(runs)}개 중 1초 미만 구간 {len(short)}개")
    for s, e, ids in short[:10]:
        print(f"    · {e - s:.2f}초 (관계 {sorted(ids)})")

    # 연속 전환 간격 — 짧은 간격이 많으면 플리커
    if len(transitions) > 1:
        gaps = [transitions[i + 1][0] - transitions[i][0] for i in range(len(transitions) - 1)]
        gaps_sorted = sorted(gaps)
        print(f"[측정] 전환 간격: 최소 {min(gaps):.2f}s / 중앙 {gaps_sorted[len(gaps)//2]:.2f}s / 최대 {max(gaps):.2f}s")
        print(f"[측정] 1초 이내 전환 간격: {sum(1 for g in gaps if g <= 1.0)}/{len(gaps)}")

    print("[OK] 플리커 측정 완료")
    return 0


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8710/ws/telemetry"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    sys.exit(asyncio.run(main(url, dur)))
