"""태그(TAG) 서브시스템 테스트.

실행: cd backend && . .venv/bin/activate && python -m unittest tests.test_tags -v

참고: 다른 테스트 모듈과 같은 프로세스에서 실행될 수 있으므로
공유 DB 상태에 대해 방어적으로 작성한다 (이름이 유일한 임시 태그 사용).
"""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("FIELDMON_DATA_DIR", tempfile.mkdtemp(prefix="fieldmon-tags-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import engine  # noqa: E402
from app import main as main_mod  # noqa: E402
from app import tags as tags_mod  # noqa: E402
from app.main import app  # noqa: E402


class TestAlarmEval(unittest.TestCase):
    """데드밴드 히스테리시스 단위 테스트."""

    def tag(self, **kw):
        base = {"alarm_high": 85.0, "alarm_low": None,
                "warn_high": 75.0, "warn_low": None, "deadband": 2.0}
        base.update(kw)
        return base

    def test_below_warn_is_normal(self):
        self.assertEqual(tags_mod.eval_tag_alarm("normal", 70.0, self.tag()), "normal")

    def test_warn_band(self):
        self.assertEqual(tags_mod.eval_tag_alarm("normal", 80.0, self.tag()), "warning")

    def test_alarm_above_limit(self):
        self.assertEqual(tags_mod.eval_tag_alarm("normal", 85.0, self.tag()), "alarm")
        self.assertEqual(tags_mod.eval_tag_alarm("normal", 90.0, self.tag()), "alarm")

    def test_deadband_keeps_alarm_until_clear(self):
        t = self.tag()
        # 85.0 진입 후 84.0 (85-2=83 기준 위) → 여전히 alarm
        self.assertEqual(tags_mod.eval_tag_alarm("alarm", 84.0, t), "alarm")
        # 83.0 밑으로 내려가야 해제. 74.0 이면 warn 구간(75 미만)이므로 normal
        self.assertEqual(tags_mod.eval_tag_alarm("alarm", 82.9, t), "warning")

    def test_low_side(self):
        t = self.tag(alarm_high=None, alarm_low=10.0, warn_high=None, warn_low=15.0, deadband=1.0)
        self.assertEqual(tags_mod.eval_tag_alarm("normal", 5.0, t), "alarm")
        self.assertEqual(tags_mod.eval_tag_alarm("alarm", 10.5, t), "alarm")
        self.assertEqual(tags_mod.eval_tag_alarm("alarm", 12.0, t), "warning")


class TestTagApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})

    @classmethod
    def tearDownClass(cls):
        cls.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        cls.client.__exit__(None, None, None)

    def test_demo_tags_seeded_on_factory(self):
        r = self.client.get("/api/tags")
        self.assertEqual(r.status_code, 200)
        names = {t["name"] for t in r.json()["tags"]}
        for expected in ("펌프A 베어링 온도", "컴프레서 토출 압력", "보일러 드럼 온도", "배전반 메인 전류"):
            self.assertIn(expected, names)
        for t in r.json()["tags"]:
            self.assertTrue(t["bound"], t["name"])
            if t["source"] == "expression":
                # 시드 직후에는 기반 값 미수신 → bad (첫 프레임 도착 후 good)
                self.assertTrue(t.get("expression"))
            else:
                self.assertEqual(t["quality"], "good")
                self.assertEqual(t["source"], "point")
        expr_names = {t["name"] for t in r.json()["tags"] if t["source"] == "expression"}
        self.assertIn("컴프레서 토출 압력 (kPa)", expr_names)
        self.assertIn("펌프 베어링 온도 편차", expr_names)

    def test_tag_groups_listed(self):
        r = self.client.get("/api/tag-groups")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(any(g["name"] == "데모 태그" for g in r.json()["groups"]))

    def test_crud_cycle_manual_tag(self):
        # 생성 (수동 태그)
        r = self.client.post("/api/tags", json={
            "name": "테스트 수동 태그", "source": "manual", "kind": "analog",
            "unit": "rpm", "description": "테스트",
        })
        self.assertEqual(r.status_code, 200, r.text)
        tid = r.json()["id"]

        # 중복 이름 → 409
        r = self.client.post("/api/tags", json={"name": "테스트 수동 태그", "source": "manual"})
        self.assertEqual(r.status_code, 409)

        # 수동 값 입력
        r = self.client.post(f"/api/tags/{tid}/value", json={"value": 123.5})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["value"], 123.5)

        # point 소스 태그에는 값 입력 불가
        pt = next(t for t in self.client.get("/api/tags").json()["tags"] if t["source"] == "point")
        r = self.client.post(f"/api/tags/{pt['id']}/value", json={"value": 1})
        self.assertEqual(r.status_code, 400)

        # 패치: 임계값/이름 변경
        r = self.client.patch(f"/api/tags/{tid}", json={"name": "테스트 수동 태그2", "warn_high": 100})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["name"], "테스트 수동 태그2")
        self.assertEqual(r.json()["warn_high"], 100)

        # 이력/통계 확인
        r = self.client.get(f"/api/tags/{tid}/history")
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(len(r.json()["points"]), 1)
        r = self.client.get(f"/api/tags/{tid}/stats?window=3600")
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(r.json()["count"], 1)
        self.assertEqual(r.json()["max"], 123.5)

        # 삭제
        r = self.client.delete(f"/api/tags/{tid}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(f"/api/tags/{tid}/stats").status_code, 404)

    def test_point_bound_tag_creation(self):
        # slave 1 의 '베어링 온도' 포인트를 찾아 태그 생성
        rows = self.client.get("/api/datapoints?device_id=1").json()["data_points"]
        target = next(p for p in rows if p["name"] == "베어링 온도")
        r = self.client.post("/api/tags", json={
            "name": "테스트 바인딩 태그", "source": "point", "point_id": target["id"],
            "warn_high": 70.0, "alarm_high": 88.0,
        })
        self.assertEqual(r.status_code, 200, r.text)
        tid = r.json()["id"]
        self.assertEqual(r.json()["point_id"], target["id"])
        # 해제 후 삭제
        self.client.delete(f"/api/tags/{tid}")

    def test_invalid_point_id_404(self):
        r = self.client.post("/api/tags", json={"name": "없는 포인트", "source": "point",
                                               "point_id": 99999})
        self.assertEqual(r.status_code, 404)

    def test_injected_frame_updates_tag(self):
        """slave 1 프레임을 주입하면 베어링 온도 88℃ → 해당 태그가 alarm 상태가 된다."""
        # 대상 태그 확인 (시드된 '펌프A 베어링 온도')
        tags = self.client.get("/api/tags").json()["tags"]
        tag = next(t for t in tags if t["point_name"] == "베어링 온도")

        # pressure=12.0bar(120), temp=88.0℃(880), current=30.0A(300)
        import struct
        payload = struct.pack("<HhH", 120, 880, 300)
        frame = engine.build_frame(1, payload)
        r = self.client.post("/api/serial/inject", json={"hex": frame.hex(" ")})
        self.assertEqual(r.status_code, 200, r.text)

        deadline = time.time() + 5.0
        seen = None
        while time.time() < deadline:
            tags = self.client.get("/api/tags").json()["tags"]
            seen = next(t for t in tags if t["id"] == tag["id"])
            if seen["value"] is not None and seen["alarm"] == "alarm":
                break
            time.sleep(0.2)
        self.assertIsNotNone(seen)
        self.assertEqual(seen["alarm"], "alarm")
        self.assertGreaterEqual(seen["value"], 85.0)

        r = self.client.get(f"/api/tags/{tag['id']}/stats?window=300")
        self.assertGreaterEqual(r.json()["count"], 1)

    def test_blank_dataset_has_no_tags(self):
        r = self.client.post("/api/db/load-dataset", json={"name": "blank", "confirm": True})
        self.assertEqual(r.status_code, 200)
        tags = self.client.get("/api/tags").json()["tags"]
        self.assertEqual(tags, [])
        # factory 로 복귀하면 샘플 태그가 다시 심어져야 한다
        self.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        tags = self.client.get("/api/tags").json()["tags"]
        self.assertGreaterEqual(len(tags), 4)


class TestTagTimestampFormat(unittest.TestCase):
    """tag_values.ts 저장 포맷 — 시간 창 필터가 실제로 동작해야 한다.

    회귀 테스트: 옛 구현은 'T' 구분자(``2026-11-21T19:08:36.229``)로 저장했다.
    SQLite ``datetime()`` 는 공백 구분(``2026-11-21 19:08:36``)이라 사전순 비교에서
    'T' > ' ' 가 되어 **같은 날짜의 모든 행이 시간 창을 통과**했다.
    → stats/history 의 창(300s 등)이 사실상 무의미해졌다.
    """

    def test_now_iso_uses_space_separator(self):
        ts = tags_mod._now_iso()
        self.assertNotIn("T", ts, f"ts 에 'T' 가 남아 있으면 시간 창 비교가 깨진다: {ts}")
        self.assertRegex(ts, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}$")

    def test_ts_from_epoch_roundtrips(self):
        import datetime
        epoch = 1795255716.5
        ts = tags_mod.ts_from_epoch(epoch)
        self.assertNotIn("T", ts)
        # 문자열 비교가 시간순이 되도록 같은 레이아웃이어야 한다.
        parsed = datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S.%f")
        self.assertAlmostEqual(parsed.timestamp(), epoch, delta=0.01)

    def test_old_format_rows_are_migrated(self):
        """기존 DB 의 'T' 포맷 행이 마이그레이션으로 정규화된다.

        앱의 공유 DB 에 의존하지 않도록 임시 DB 로 격리해 검증한다
        (테스트 클래스 실행 순서와 무관하게 통과해야 한다).
        """
        import asyncio

        import aiosqlite

        from app import db as dbmod

        async def run():
            tmp = tempfile.mkdtemp(prefix="fieldmon-migrate-")
            db = await aiosqlite.connect(Path(tmp) / "m.db")
            await db.execute(
                "CREATE TABLE tag_values ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " tag_id INTEGER NOT NULL,"
                " ts TEXT NOT NULL,"
                " value REAL,"
                " value_text TEXT,"
                " quality TEXT NOT NULL DEFAULT 'good')"
            )
            await db.execute(
                "INSERT INTO tag_values (tag_id, ts, value, quality) VALUES (?,?,?,?)",
                (999999, "2026-11-21T10:00:00.000", 1.0, "good"),
            )
            await db.commit()

            migrated = await dbmod.migrate_tag_value_timestamps(db)
            row = await (await db.execute(
                "SELECT ts FROM tag_values WHERE tag_id=999999")).fetchone()
            await db.close()
            return migrated, row[0]

        migrated, ts = asyncio.run(run())
        self.assertEqual(migrated, 1)
        self.assertNotIn("T", ts)
        self.assertEqual(ts, "2026-11-21 10:00:00.000")

    def test_migration_is_idempotent(self):
        """이미 정규화된 DB 에서 마이그레이션은 0건을 바꾸고 오류를 내지 않는다."""
        import asyncio

        import aiosqlite

        from app import db as dbmod

        async def run():
            tmp = tempfile.mkdtemp(prefix="fieldmon-migrate2-")
            db = await aiosqlite.connect(Path(tmp) / "m.db")
            await db.execute(
                "CREATE TABLE tag_values ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " tag_id INTEGER NOT NULL,"
                " ts TEXT NOT NULL,"
                " value REAL,"
                " value_text TEXT,"
                " quality TEXT NOT NULL DEFAULT 'good')"
            )
            await db.execute(
                "INSERT INTO tag_values (tag_id, ts, value, quality) VALUES (?,?,?,?)",
                (1, "2026-11-21 10:00:00.000", 1.0, "good"),
            )
            await db.commit()
            first = await dbmod.migrate_tag_value_timestamps(db)
            second = await dbmod.migrate_tag_value_timestamps(db)
            await db.close()
            return first, second

        first, second = asyncio.run(run())
        self.assertEqual(first, 0)
        self.assertEqual(second, 0)

    def test_migration_handles_missing_table(self):
        """tag_values 테이블이 아직 없는 DB (최초 부팅) 에서도 예외 없이 넘어간다."""
        import asyncio

        import aiosqlite

        from app import db as dbmod

        async def run():
            tmp = tempfile.mkdtemp(prefix="fieldmon-migrate3-")
            db = await aiosqlite.connect(Path(tmp) / "m.db")
            result = await dbmod.migrate_tag_value_timestamps(db)
            await db.close()
            return result

        self.assertEqual(asyncio.run(run()), 0)


class TestTagWindowContract(unittest.TestCase):
    """'?window=300s|3600s|86400s' 계약 — 스펙에 적힌 표기를 그대로 받는다."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})
        r = cls.client.post("/api/tags", json={
            "name": "창 계약 테스트 태그", "source": "manual", "kind": "analog",
        })
        cls.tag_id = r.json()["id"]

    @classmethod
    def tearDownClass(cls):
        cls.client.delete(f"/api/tags/{cls.tag_id}")
        cls.client.__exit__(None, None, None)

    def test_stats_accepts_window_suffix_forms(self):
        for w in ("300s", "3600s", "86400s"):
            r = self.client.get(f"/api/tags/{self.tag_id}/stats?window={w}")
            self.assertEqual(r.status_code, 200, f"window={w}")
            # 응답의 window 는 초 단위 정수
            self.assertEqual(r.json()["window"], int(w[:-1]))
            for key in ("min", "max", "avg", "count"):
                self.assertIn(key, r.json())

    def test_stats_accepts_plain_seconds(self):
        r = self.client.get(f"/api/tags/{self.tag_id}/stats?window=300")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["window"], 300)

    def test_stats_rejects_unknown_window(self):
        """알 수 없는 창은 조용히 기본값으로 떨어지지 않고 400 이어야 한다."""
        r = self.client.get(f"/api/tags/{self.tag_id}/stats?window=abc")
        self.assertEqual(r.status_code, 400)

    def test_stats_missing_tag_returns_404(self):
        self.assertEqual(self.client.get("/api/tags/99999/stats?window=300s").status_code, 404)

    def test_history_accepts_from_to_epoch(self):
        """'?limit&from&to' — epoch(초) 경계로 시계열을 잘라낸다."""
        now = time.time()
        r = self.client.get(
            f"/api/tags/{self.tag_id}/history?limit=100&from={now - 3600}&to={now}"
        )
        self.assertEqual(r.status_code, 200)
        points = r.json()["points"]
        self.assertIsInstance(points, list)
        for p in points:
            self.assertIn("ts", p)
            self.assertIn("value", p)
            self.assertIn("quality", p)

    def test_history_from_to_filters_out_old_rows(self):
        """from 을 미래로 잡으면 과거 행이 모두 걸러진다 (시간 창 필터가 실제로 동작)."""
        now = time.time()
        r = self.client.get(
            f"/api/tags/{self.tag_id}/history?limit=100&from={now + 3600}&to={now + 7200}"
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["points"], [])

    def test_history_limit_is_capped(self):
        r = self.client.get(f"/api/tags/{self.tag_id}/history?limit=99999")
        self.assertEqual(r.status_code, 200)

    def test_history_missing_tag_returns_404(self):
        self.assertEqual(self.client.get("/api/tags/99999/history").status_code, 404)


class TestTagRetention(unittest.TestCase):
    """보관기간 (FIELDMON_TAG_HISTORY_DAYS) 설정과 정리."""

    def test_history_days_default_and_override(self):
        old = os.environ.get(tags_mod.TAG_HISTORY_DAYS_ENV)
        try:
            os.environ.pop(tags_mod.TAG_HISTORY_DAYS_ENV, None)
            self.assertEqual(tags_mod.tag_history_days(), 7)

            os.environ[tags_mod.TAG_HISTORY_DAYS_ENV] = "3"
            self.assertEqual(tags_mod.tag_history_days(), 3)

            # 잘못된 값 → 기본값으로 대체 (0 이나 음수가 되면 안 된다)
            os.environ[tags_mod.TAG_HISTORY_DAYS_ENV] = "not-a-number"
            self.assertEqual(tags_mod.tag_history_days(), 7)

            os.environ[tags_mod.TAG_HISTORY_DAYS_ENV] = "0"
            self.assertEqual(tags_mod.tag_history_days(), 7)
        finally:
            if old is None:
                os.environ.pop(tags_mod.TAG_HISTORY_DAYS_ENV, None)
            else:
                os.environ[tags_mod.TAG_HISTORY_DAYS_ENV] = old


if __name__ == "__main__":
    unittest.main()
