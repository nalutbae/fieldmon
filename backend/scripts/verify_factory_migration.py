"""factory 프로파일 이관 검증 — 구버전(db.py SEED_*, engine.py WAVE_TABLE)과 1:1 대조.

E3 리팩터링이 기존 시드/파형 값을 그대로 옮겼는지 확인한다.
/tmp/old_db.py, /tmp/old_engine.py (git show HEAD:...) 와 비교한다.

실행: cd backend && .venv/bin/python scripts/verify_factory_migration.py
"""

import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # dataclass 가 cls.__module__ 를 sys.modules 에서 찾는다 — 먼저 등록해야 한다
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


old = _load("old_db", "/tmp/old_db.py")
old_e = _load("old_engine", "/tmp/old_engine.py")

from app.datasets import factory  # noqa: E402

failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"  — {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(label)


# ---------- devices ----------
old_dev = list(old.SEED_DEVICES)
new_dev = [(d.slave_address, d.name, d.description, d.pos_x, d.pos_y, d.pos_z)
           for d in factory.DATASET.devices]
check("기기 10대 — 이름/설명/좌표 일치", old_dev == new_dev,
      f"old={old_dev} new={new_dev}")
check("기기 건수 = 10", len(new_dev) == 10, str(len(new_dev)))
check("mesh_id = 'box' (기존 시드 기본값)",
      all(d.mesh_id == "box" for d in factory.DATASET.devices))

# ---------- points ----------
old_pts = {s: [(n, bi, bl, dt, sc, u, amn, amx)
               for (n, bi, bl, dt, sc, u, amn, amx) in lst]
           for s, lst in old.SEED_POINTS}
new_pts = {s: [(p.name, p.byte_index, p.byte_length, p.data_type, p.scale, p.unit,
                p.alarm_min, p.alarm_max) for p in pts]
           for s, pts in factory.DATASET.points.items()}
check("포인트 — 오프셋/타입/scale/단위/임계값 일치", old_pts == new_pts)
check("포인트 건수 = 22",
      sum(len(v) for v in new_pts.values()) == 22,
      str(sum(len(v) for v in new_pts.values())))

# ---------- relations ----------
old_rel = list(old.SEED_RELATIONS)
new_rel = [(r.source_slave, r.source_point, r.target_slave, r.target_point,
            r.condition_op, r.threshold, r.description, r.color)
           for r in factory.DATASET.relations]
check("관계 4건 — 조건/임계값/설명/색 일치", old_rel == new_rel)
check("관계 건수 = 4", len(new_rel) == 4, str(len(new_rel)))

# ---------- wave table ----------
ow = old_e.WAVE_TABLE
nw = factory.DATASET.wave_table
check("파형 키 집합 일치 (22개)", set(ow) == set(nw),
      f"old-only={set(ow) - set(nw)} new-only={set(nw) - set(ow)}")
mismatch = []
for k, a in ow.items():
    b = nw.get(k)
    if b is None:
        mismatch.append((k, "MISSING"))
        continue
    fa = (a.base, a.amp, a.period, a.phase, a.noise, a.min_v, a.max_v)
    fb = (b.base, b.amp, b.period, b.phase, b.noise, b.min_v, b.max_v)
    if fa != fb:
        mismatch.append((k, fa, fb))
check("파형 파라미터(base/amp/period/phase/noise/min/max) 일치",
      not mismatch, str(mismatch))

# ---------- spike scenarios ----------
print(f"      구버전 _SPIKE_SCENARIOS: {old_e._SPIKE_SCENARIOS}")
print(f"      신버전 spike_scenarios : {factory.DATASET.spike_scenarios}")
# 기존 스파이크 2건(드럼 온도/메인 전류) + 기존 sample_device 하드코딩 2건
# (1,'베어링 온도'), (3,'토출 압력') 이 데이터셋 스파이크로 편입됐어야 한다.
new_spike_keys = {(s, n) for s, n, *_ in factory.DATASET.spike_scenarios}
old_spike_keys = {(s, n) for s, n, *_ in old_e._SPIKE_SCENARIOS}
check("기존 시드 스파이크 2건 유지", old_spike_keys <= new_spike_keys,
      f"old={old_spike_keys} new={new_spike_keys}")
check("하드코딩 스파이크 2건 데이터셋으로 편입",
      {(1, "베어링 온도"), (3, "토출 압력")} <= new_spike_keys,
      str(new_spike_keys))

# ---------- scale 규약 ----------
# FLOAT32 + scale=0.001 → raw 420000 ↔ 420 kW
w7 = nw[(7, "수전력")]
check("FLOAT32 scale=0.001 → raw 420000 ↔ 420 kW (수전력)",
      w7.base == 420.0 and abs(420.0 / 0.001 - 420000) < 1e-6, str(w7.base))
w10 = nw[(10, "유효 전력")]
check("FLOAT32 scale=0.001 → raw 180000 ↔ 180 kW (유효 전력)",
      w10.base == 180.0 and abs(180.0 / 0.001 - 180000) < 1e-6, str(w10.base))

print()
if failures:
    print(f"검증 실패 {len(failures)}건: {failures}")
    sys.exit(1)
print("factory 프로파일 이관 검증 — 전 항목 일치 (PASS)")
