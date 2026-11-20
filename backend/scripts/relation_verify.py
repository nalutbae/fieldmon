"""관계(Relations) 통합 검증 — 4가지 축을 한 번에 측정한다.

  1. 시드 관계 4개가 실제로 발동하는가 (임계값을 넘는 스파이크 시나리오)
  2. 관계별 on/off 전환 횟수와 활성 지속 시간 (플리커 지표)
  3. 히스테리시스 적용 후 "1초 미만 활성 구간"이 사라졌는가
  4. 전환 간격 분포 (짧은 간격이 많으면 깜빡임)

사용법:
  python scripts/relation_verify.py [ws://127.0.0.1:8710/ws/telemetry] [초]

종료 코드 0 = 모든 관계 발동 확인 + 플리커 없음, 1 = 실패
"""

import asyncio
import json
import sys
import time

import websockets

TIMEOUT_S = 120.0

# 시드 관계 4개 (backend/app/db.py 의 seed 와 동일)
SEED_RELATIONS = {
    1: "사출성형 펌프 A · 베어링 온도 > 75 → 냉각팬 1호기 · 팬 RPM",
    2: "공기 컴프레서 A · 토출 압력 > 9.0 → 냉각팬 1호기 · 팬 RPM",
    3: "보일러 본체 · 드럼 온도 > 175 → 사출성형 펌프 A · 토출 압력",
    4: "메인 배전반 · 메인 전류 > 420 → 자가용 발전기 · 수전력",
}

# 관계별 소스 포인트 (관계 이름으로 매핑)
SOURCE_POINT = {
    1: ("사출성형 펌프 A", "베어링 온도"),
    2: ("공기 컴프레서 A", "토출 압력"),
    3: ("보일러 본체", "드럼 온도"),
    4: ("메인 배전반", "메인 전류"),
}


def point_value(snap, device_name, point_name):
    """스냅샷에서 특정 기기/포인트의 현재값을 찾는다."""
    for d in snap.get("devices", []):
        if d["name"] != device_name:
            continue
        for v in d.get("values", []):
            if v["name"] == point_name:
                return v["value"]
    return None


async def main(url: str, duration: float) -> int:
    deadline = time.time() + duration
    # (relation_id) -> [state history] : True=active, False=inactive
    states: dict[int, list[tuple[float, bool]]] = {}
    # relation_id -> [(ts, 소스 값)] — 임계값 근처 움직임 추적용
    src_values: dict[int, list[tuple[float, float]]] = {}
    seen_active: set[int] = set()
    samples = 0
    last_ts = None

    async with websockets.connect(url) as ws:
        while time.time() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=15)
            except asyncio.TimeoutError:
                print("[FAIL] 스냅샷 수신 타임아웃")
                return 1
            snap = json.loads(raw)
            samples += 1
            ts = snap["ts"]
            last_ts = ts

            active_ids = {r["id"] for r in snap.get("active_relations", [])}
            seen_active |= active_ids
            for rid in SEED_RELATIONS:
                states.setdefault(rid, []).append((ts, rid in active_ids))

            # 관계별 소스 값을 추적 (임계값 근처에서 왔다 갔다 하는지 확인)
            for rid, (dev_name, pt_name) in SOURCE_POINT.items():
                val = point_value(snap, dev_name, pt_name)
                if val is not None:
                    src_values.setdefault(rid, []).append((ts, val))

    print(f"[측정] {samples}개 스냅샷 / {duration:.0f}초 (마지막 ts={last_ts})")
    print()

    # ---- 축 1: 시드 관계 4개 발동 여부 ----
    print("=== 축 1: 시드 관계 발동 여부 ===")
    missing = []
    for rid, desc in SEED_RELATIONS.items():
        if rid in seen_active:
            print(f"    [OK]  관계 #{rid} 발동 확인 — {desc}")
        else:
            print(f"    [NG]  관계 #{rid} 발동 안 됨 — {desc}")
            missing.append(rid)
    print()

    # ---- 축 2/3: 관계별 전환 횟수 + 활성 지속 시간 ----
    print("=== 축 2: 관계별 전환 횟수 / 활성 지속 시간 ===")
    flickery = []
    for rid, desc in SEED_RELATIONS.items():
        hist = states.get(rid, [])
        if not hist:
            continue
        on_count = sum(1 for i in range(1, len(hist)) if hist[i][1] and not hist[i - 1][1])
        off_count = sum(1 for i in range(1, len(hist)) if not hist[i][1] and hist[i - 1][1])

        # 연속 활성 구간 길이
        runs = []
        run_start = None
        for ts, active in hist:
            if active and run_start is None:
                run_start = ts
            elif not active and run_start is not None:
                runs.append((run_start, ts))
                run_start = None
        if run_start is not None:
            runs.append((run_start, hist[-1][0]))

        durations = [e - s for s, e in runs]
        short = [d for d in durations if d < 1.0]
        min_run = min(durations) if durations else 0.0
        max_run = max(durations) if durations else 0.0

        print(f"    관계 #{rid}: ON {on_count}회 / OFF {off_count}회 / 활성 구간 {len(runs)}개 "
              f"(최소 {min_run:.1f}s, 최대 {max_run:.1f}s, 1초 미만 {len(short)}개)")
        if short:
            flickery.append((rid, short))
            for s, e in runs:
                if (e - s) < 1.0:
                    print(f"        · 짧은 구간 {e - s:.2f}s")
    print()

    # ---- 축 4: 전환 간격 ----
    print("=== 축 3: 전환 간격 분포 ===")
    gaps = []
    for rid in SEED_RELATIONS:
        hist = states.get(rid, [])
        trans = [hist[i][0] for i in range(1, len(hist)) if hist[i][1] != hist[i - 1][1]]
        for i in range(len(trans) - 1):
            gaps.append(trans[i + 1] - trans[i])
    if gaps:
        gs = sorted(gaps)
        print(f"    관계별 전환 간격: 최소 {min(gaps):.2f}s / 중앙 {gs[len(gs)//2]:.2f}s / 최대 {max(gaps):.2f}s")
        print(f"    1초 이내 전환 간격: {sum(1 for g in gaps if g <= 1.0)}/{len(gaps)}")
    print()

    # ---- 축 5: 소스 값과 임계값의 거리 (히스테리시스 밴드 확인) ----
    print("=== 축 4: 소스 값 범위 / 임계값 근접도 ===")
    thresholds = {1: 75.0, 2: 9.0, 3: 175.0, 4: 420.0}
    for rid, thr in thresholds.items():
        vals = [v for _, v in src_values.get(rid, [])]
        if not vals:
            continue
        crosses = sum(1 for v in vals if v > thr)
        # 임계값 근처(±10%)에 머무는 샘플 비율 — 이게 높을수록 플리커 위험
        near = sum(1 for v in vals if abs(v - thr) <= thr * 0.10)
        print(f"    관계 #{rid}: 소스 {min(vals):.1f}~{max(vals):.1f} (임계 {thr}) / "
              f"초과 샘플 {crosses}/{len(vals)} / 근접(±10%) {near}/{len(vals)}")
    print()

    # ---- 판정 ----
    print("=== 판정 ===")
    failed = False
    if missing:
        print(f"    [FAIL] 발동하지 않은 관계: {missing}")
        failed = True
    else:
        print("    [OK] 시드 관계 4개 모두 발동")

    if flickery:
        print(f"    [FAIL] 1초 미만 활성 구간이 남은 관계: {[r for r, _ in flickery]}")
        failed = True
    else:
        print("    [OK] 1초 미만 활성 구간 없음 (플리커 없음)")

    if gaps and sum(1 for g in gaps if g <= 1.0) > 0:
        print(f"    [WARN] 1초 이내 전환 간격 {sum(1 for g in gaps if g <= 1.0)}개 — 스파이크 경계에서 정상")

    if failed:
        return 1
    print("\n[OK] 관계 통합 검증 통과")
    return 0


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8710/ws/telemetry"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
    sys.exit(asyncio.run(main(url, dur)))
