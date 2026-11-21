"""FieldMon 데이터셋 프로파일 회귀 테스트.

factory / water / building / blank 네 가지 프로파일과 전환 API 를 검증한다.

실행: cd backend && . .venv/bin/activate && python -m unittest discover -s tests -v

기존 test_api.py 와 동일하게 FIELDMON_DATA_DIR 을 임시 디렉터리로 지정해
운영 DB 를 건드리지 않는다.
"""

import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

_TMP_DATA = tempfile.mkdtemp(prefix="fieldmon-dataset-test-")
os.environ["FIELDMON_DATA_DIR"] = _TMP_DATA
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aiosqlite  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import datasets as datasets_mod  # noqa: E402
from app import db as dbmod  # noqa: E402
from app import engine  # noqa: E402
from app import main as main_mod  # noqa: E402
from app.main import app  # noqa: E402


# ---------- 프로파일별 기대 건수 ----------
EXPECTED_COUNTS = {
    "factory": (10, 22, 4),
    "water": (10, 26, 4),
    "building": (10, 26, 4),
    "blank": (0, 0, 0),
}


class TestDatasetRegistry(unittest.TestCase):
    """데이터셋 레지스트리 자체의 검증 (DB 없이 순수 정의 검사)."""

    def test_all_four_profiles_registered(self):
        ids = [ds.id for ds in datasets_mod.list_datasets()]
        self.assertEqual(ids, ["factory", "water", "building", "blank"])

    def test_default_dataset_is_factory(self):
        self.assertEqual(datasets_mod.DEFAULT_DATASET_ID, "factory")

    def test_get_dataset_normalizes_input(self):
        self.assertIsNotNone(datasets_mod.get_dataset("factory"))
        self.assertIsNotNone(datasets_mod.get_dataset("  WATER  "))
        self.assertIsNone(datasets_mod.get_dataset("nope"))
        self.assertIsNone(datasets_mod.get_dataset(""))

    def test_profile_counts_match_expectation(self):
        for ds in datasets_mod.list_datasets():
            devices, points, relations = EXPECTED_COUNTS[ds.id]
            self.assertEqual(ds.device_count, devices, ds.id)
            self.assertEqual(ds.point_count, points, ds.id)
            self.assertEqual(ds.relation_count, relations, ds.id)

    def test_blank_profile_is_completely_empty(self):
        """blank 는 기기/포인트/관계/파형/스파이크가 전부 0건이어야 한다."""
        ds = datasets_mod.get_dataset("blank")
        self.assertEqual(ds.devices, ())
        self.assertEqual(ds.points, {})
        self.assertEqual(ds.relations, ())
        self.assertEqual(ds.wave_table, {})
        self.assertEqual(ds.spike_scenarios, ())

    def test_factory_profile_keeps_legacy_seed_shape(self):
        """factory 는 기존 시드 그대로 — 10기기/22포인트/4관계."""
        ds = datasets_mod.get_dataset("factory")
        self.assertEqual(ds.device_count, 10)
        self.assertEqual(ds.point_count, 22)
        self.assertEqual(ds.relation_count, 4)
        names = [d.name for d in ds.devices]
        for expected in ("사출성형 펌프 A", "냉각팬 1호기", "메인 배전반"):
            self.assertIn(expected, names)

    def test_water_profile_device_names(self):
        ds = datasets_mod.get_dataset("water")
        names = {d.name for d in ds.devices}
        for expected in ("원수펌프", "침전지 교반기", "급속여과지", "응집제 주입펌프",
                         "염소 주입기", "송수펌프", "슬러지 탈수기", "저류조 수위계",
                         "공정수 유량계", "배수펌프장"):
            self.assertIn(expected, names)

    def test_building_profile_device_names(self):
        ds = datasets_mod.get_dataset("building")
        names = {d.name for d in ds.devices}
        for expected in ("AHU", "엘리베이터", "조명 제어", "냉동기", "보일러",
                         "급수펌프", "주차관제", "방재반", "전력량계"):
            self.assertIn(expected, names)
        # 팬코일유닛 — 약칭(FCU) 으로만 두지 않는다
        self.assertTrue(
            any("팬코일" in n or n == "FCU" for n in names),
            names,
        )

    def test_every_point_has_a_wave_definition(self):
        """파형이 없는 포인트는 시뮬레이터가 폴백값으로 덮어써진다 — 정의가 있어야 한다."""
        for ds in datasets_mod.list_datasets():
            if ds.id == "blank":
                continue
            self.assertEqual(set(ds.point_keys()), set(ds.wave_table), ds.id)

    def test_relations_reference_existing_points(self):
        for ds in datasets_mod.list_datasets():
            keys = ds.point_keys()
            for r in ds.relations:
                self.assertIn((r.source_slave, r.source_point), keys, ds.id)
                self.assertIn((r.target_slave, r.target_point), keys, ds.id)

    def test_summary_shape(self):
        s = datasets_mod.get_dataset("water").summary(current=True)
        self.assertEqual(
            set(s),
            {"id", "name", "description", "devices", "points", "relations", "current"},
        )
        self.assertTrue(s["current"])

    def test_dataset_definitions_are_json_serializable(self):
        """raw 정의는 dict/list 리터럴 — 그대로 JSON 덤프가 가능해야 한다."""
        from app.datasets import building, factory, water

        for mod in (factory, building, water):
            raw = mod.RAW
            text = json.dumps(raw, ensure_ascii=False)
            self.assertEqual(json.loads(text), raw)


class TestSimulatorInjection(unittest.TestCase):
    """WAVE_TABLE 을 데이터셋별로 주입할 수 있는지."""

    def test_default_simulator_uses_factory_wave_table(self):
        sim = engine.Simulator()
        self.assertEqual(len(sim.wave_table), 22)
        self.assertIs(sim.wave_table, engine.WAVE_TABLE)

    def test_use_dataset_replaces_wave_and_spike(self):
        sim = engine.Simulator()
        water = datasets_mod.get_dataset("water")
        sim.use_dataset(water)
        self.assertEqual(len(sim.wave_table), water.point_count)
        self.assertNotEqual(len(sim.wave_table), 22)
        self.assertEqual(len(sim.spike_scenarios), len(water.spike_scenarios))

    def test_use_dataset_blank_yields_empty_wave_table(self):
        sim = engine.Simulator()
        sim.use_dataset(datasets_mod.get_dataset("blank"))
        self.assertEqual(sim.wave_table, {})
        self.assertEqual(sim.spike_scenarios, ())

    def test_sampled_values_match_dataset_points(self):
        """프로파일의 포인트가 아니라면 샘플 맵에 값이 없어야 한다."""
        sim = engine.Simulator()
        sim.use_dataset(datasets_mod.get_dataset("water"))
        values = sim.sample_device(1, 1000.0)
        self.assertTrue(values)
        for name in values:
            self.assertIn((1, name), datasets_mod.get_dataset("water").wave_table)


class TestDatasetApi(unittest.TestCase):
    """GET /api/datasets 와 POST /api/db/load-dataset."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})

    @classmethod
    def tearDownClass(cls):
        # 테스트가 다른 프로파일로 전환했을 수 있으므로 factory 로 되돌려 둔다
        cls.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        cls.client.__exit__(None, None, None)

    # ---------- 목록 조회 ----------

    def test_get_datasets_returns_four_profiles(self):
        r = self.client.get("/api/datasets")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIsInstance(body, list)
        self.assertEqual(len(body), 4)
        self.assertEqual([d["id"] for d in body], ["factory", "water", "building", "blank"])

    def test_get_datasets_item_shape(self):
        body = self.client.get("/api/datasets").json()
        for item in body:
            self.assertEqual(
                set(item),
                {"id", "name", "description", "devices", "points", "relations", "current"},
            )

    def test_get_datasets_marks_exactly_one_current(self):
        body = self.client.get("/api/datasets").json()
        current = [d["id"] for d in body if d["current"]]
        self.assertEqual(len(current), 1)

    # ---------- 전환 ----------

    def test_load_dataset_without_confirm_returns_400(self):
        r = self.client.post("/api/db/load-dataset", json={"name": "water"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("confirm", r.text)

    def test_load_dataset_with_confirm_false_returns_400(self):
        r = self.client.post("/api/db/load-dataset", json={"name": "water", "confirm": False})
        self.assertEqual(r.status_code, 400)

    def test_load_dataset_unknown_name_returns_404(self):
        r = self.client.post("/api/db/load-dataset", json={"name": "nope", "confirm": True})
        self.assertEqual(r.status_code, 404)

    def test_load_dataset_missing_name_returns_400(self):
        r = self.client.post("/api/db/load-dataset", json={"confirm": True})
        self.assertEqual(r.status_code, 400)

    # ---------- 라운드트립: factory → water → blank → factory ----------

    def _counts(self):
        devices = self.client.get("/api/devices").json()["devices"]
        points = self.client.get("/api/datapoints").json()["data_points"]
        relations = self.client.get("/api/relations").json()["relations"]
        return len(devices), len(points), len(relations)

    def test_roundtrip_factory_water_blank_factory(self):
        for ds_id in ("factory", "water", "blank", "factory"):
            r = self.client.post("/api/db/load-dataset", json={"name": ds_id, "confirm": True})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["dataset"], ds_id)

            devices, points, relations = EXPECTED_COUNTS[ds_id]
            self.assertEqual(self._counts(), (devices, points, relations),
                             f"{ds_id} 전환 후 건수 불일치")

            # 현재 활성 프로파일 표시가 따라간다
            body = self.client.get("/api/datasets").json()
            current = [d["id"] for d in body if d["current"]]
            self.assertEqual(current, [ds_id])

    def test_switch_resets_telemetry_and_memory_state(self):
        """전환하면 텔레메트리는 초기화되고 메모리 상태도 비워진다."""
        # water 로 전환 → 패킷 발생 → 다시 전환하면 0 으로 돌아간다
        self.client.post("/api/db/load-dataset", json={"name": "water", "confirm": True})
        self.client.post("/api/serial/simulator", json={"enabled": True})
        self._wait_for_packets()
        self.assertGreater(self.client.get("/api/stats").json()["total_packets"], 0)

        self.client.post("/api/serial/simulator", json={"enabled": False})
        self.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        stats = self.client.get("/api/stats").json()
        self.assertEqual(stats["total_packets"], 0)
        self.assertEqual(self.client.get("/api/logs").json()["logs"], [])

    def test_blank_profile_keeps_no_devices(self):
        self.client.post("/api/db/load-dataset", json={"name": "blank", "confirm": True})
        self.assertEqual(self._counts(), (0, 0, 0))
        self.assertEqual(self.client.get("/api/devices").json()["devices"], [])
        self.assertEqual(self.client.get("/api/relations").json()["relations"], [])

    def test_blank_profile_simulator_broadcasts_nothing(self):
        """blank 상태에서는 기기가 0대 — 시뮬레이터가 조용히 아무것도 방송하지 않는다."""
        self.client.post("/api/db/load-dataset", json={"name": "blank", "confirm": True})
        self.client.post("/api/serial/simulator", json={"enabled": True})
        try:
            self._wait_for_packets(min_expected=0, wait_s=1.5)
            stats = self.client.get("/api/stats").json()
            self.assertEqual(stats["total_packets"], 0, "blank 상태에서 패킷이 방송되었다")
            self.assertEqual(stats["devices_total"], 0)
        finally:
            self.client.post("/api/serial/simulator", json={"enabled": False})

    def test_water_profile_devices_are_visible(self):
        self.client.post("/api/db/load-dataset", json={"name": "water", "confirm": True})
        devices = self.client.get("/api/devices").json()["devices"]
        self.assertEqual(len(devices), 10)
        names = {d["name"] for d in devices}
        self.assertIn("침전지 교반기", names)
        self.assertNotIn("사출성형 펌프 A", names)  # factory 전용 기기가 사라져야 한다

    def test_building_profile_devices_are_visible(self):
        self.client.post("/api/db/load-dataset", json={"name": "building", "confirm": True})
        devices = self.client.get("/api/devices").json()["devices"]
        self.assertEqual(len(devices), 10)
        names = {d["name"] for d in devices}
        self.assertIn("AHU", names)
        self.assertNotIn("사출성형 펌프 A", names)

    # ---------- 헬퍼 ----------

    def _wait_for_packets(self, min_expected: int = 1, wait_s: float = 3.0):
        """패킷이 올라올 때까지 잠깐 대기 (테스트는 결정론적이어야 하므로 상한을 둔다)."""
        deadline = time.time() + wait_s
        while time.time() < deadline:
            if self.client.get("/api/stats").json()["total_packets"] >= min_expected:
                return
            time.sleep(0.1)


class TestDatasetPersistence(unittest.TestCase):
    """활성 프로파일이 DB 에 저장되고 재부팅 시 복원되는지."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})

    @classmethod
    def tearDownClass(cls):
        cls.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        cls.client.__exit__(None, None, None)

    def test_active_dataset_is_persisted_in_settings(self):
        """전환한 프로파일이 app_settings 에 기록된다."""
        self.client.post("/api/db/load-dataset", json={"name": "building", "confirm": True})

        async def _read():
            db = await aiosqlite.connect(str(main_mod.DB_PATH))
            try:
                return await dbmod.get_setting(db, dbmod.SETTING_DATASET)
            finally:
                await db.close()

        stored = asyncio.run(_read())
        self.assertEqual(stored, "building")

    def test_seed_if_empty_does_not_reseed_existing_profile(self):
        """blank 로 전환한 뒤 재부팅해도 blank 가 유지된다 (0건짜리여도 재심으면 안 된다)."""
        self.client.post("/api/db/load-dataset", json={"name": "blank", "confirm": True})

        async def _reseed():
            db = await aiosqlite.connect(str(main_mod.DB_PATH))
            try:
                await dbmod.seed_if_empty(db, dataset="factory")
                row = await (await db.execute("SELECT COUNT(*) FROM devices")).fetchone()
                return row[0]
            finally:
                await db.close()

        count = asyncio.run(_reseed())
        self.assertEqual(count, 0, "blank 프로파일이 factory 로 덮어써졌다")

    def test_infer_dataset_detects_factory_signature(self):
        """구버전 DB (설정 없음 + 기기 있음) 에서 factory 로 추정된다."""
        async def _infer():
            db = await aiosqlite.connect(str(main_mod.DB_PATH))
            try:
                await db.execute("DELETE FROM app_settings WHERE key=?", (dbmod.SETTING_DATASET,))
                await db.commit()
                return await dbmod.infer_dataset(db)
            finally:
                await db.close()

        self.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        self.assertEqual(asyncio.run(_infer()), "factory")


if __name__ == "__main__":
    unittest.main()
