"""입력 검증 · 데이터 품질 · 운영 안전성 회귀 테스트.

- 잘못된 입력은 500 이 아니라 400/404/409 로 거절된다
- 이미 DB 에 들어간 잘못된 포인트 정의가 기기 전체를 침묵시키지 않는다
- 침묵한 기기의 태그는 'stale' 품질로 내려가고, 파생 태그로 전파된다
- 데이터셋 전환 후 재사용된 태그 id 에 이전 프로파일의 값이 남지 않는다
- 파괴적 초기화는 GET 으로 실행되지 않고, 백업 파일은 디스크에 쌓이지 않는다

실행: cd backend && python -m unittest tests.test_hardening -v
"""

import os
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("FIELDMON_DATA_DIR", tempfile.mkdtemp(prefix="fieldmon-hardening-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import engine  # noqa: E402
from app import main as main_mod  # noqa: E402
from app import tags as tags_mod  # noqa: E402
from app.main import app  # noqa: E402


class _AppCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})
        cls.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})

    @classmethod
    def tearDownClass(cls):
        cls.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        cls.client.__exit__(None, None, None)

    def run_async(self, fn, *args):
        return self.client.portal.call(fn, *args)

    def devices(self):
        return self.client.get("/api/devices").json()["devices"]

    def points(self):
        return self.client.get("/api/datapoints").json()["data_points"]


class TestInputValidation(_AppCase):
    def assertStatus(self, resp, code):
        self.assertEqual(resp.status_code, code, resp.text)

    def test_device_update_rejects_bad_values(self):
        d1, d2 = self.devices()[:2]
        url = f"/api/devices/{d1['id']}"
        self.assertStatus(self.client.put(url, json={"slave_address": d2["slave_address"]}), 409)
        self.assertStatus(self.client.put(url, json={"slave_address": 999}), 400)
        self.assertStatus(self.client.put(url, json={"pos_x": "abc"}), 400)
        self.assertStatus(self.client.put(url, json={"name": "  "}), 400)
        self.assertStatus(self.client.put("/api/devices/99999", json={"name": "x"}), 404)

    def test_device_create_rejects_bad_coordinates(self):
        self.assertStatus(self.client.post("/api/devices", json={"slave_address": 200, "pos_x": "abc"}), 400)
        self.assertStatus(self.client.post("/api/devices", json={"slave_address": "abc"}), 400)

    def test_point_update_keeps_type_and_length_consistent(self):
        p = next(p for p in self.points() if p["data_type"] == "UINT16")
        url = f"/api/datapoints/{p['id']}"
        self.assertStatus(self.client.put(url, json={"byte_length": 4}), 400)
        # 타입만 바꾸면 길이는 자동으로 맞춰진다
        self.assertStatus(self.client.put(url, json={"data_type": "INT16"}), 200)
        after = next(x for x in self.points() if x["id"] == p["id"])
        self.assertEqual((after["data_type"], after["byte_length"]), ("INT16", 2))
        self.client.put(url, json={"data_type": "UINT16"})

    def test_point_rejects_out_of_frame_and_bad_numbers(self):
        p = self.points()[0]
        url = f"/api/datapoints/{p['id']}"
        self.assertStatus(self.client.put(url, json={"byte_index": -1}), 400)
        # byte_index + byte_length 가 255 를 넘으면 시뮬레이터 프레임 조립이 실패한다
        self.assertStatus(self.client.put(url, json={"byte_index": 254, "data_type": "UINT16"}), 400)
        self.assertStatus(self.client.put(url, json={"device_id": 99999}), 404)
        self.assertStatus(self.client.put(url, json={"scale": 0}), 400)
        self.assertStatus(self.client.put(url, json={"alarm_min": 100, "alarm_max": 1}), 400)
        dev = self.devices()[0]
        self.assertStatus(self.client.post("/api/datapoints", json={
            "device_id": dev["id"], "name": "x", "byte_index": 20, "alarm_max": "high"}), 400)

    def test_point_alarm_bound_can_be_cleared_with_null(self):
        p = next(p for p in self.points() if p["alarm_max"] is not None)
        url = f"/api/datapoints/{p['id']}"
        self.assertStatus(self.client.put(url, json={"alarm_max": None}), 200)
        self.assertIsNone(next(x for x in self.points() if x["id"] == p["id"])["alarm_max"])
        self.client.put(url, json={"alarm_max": p["alarm_max"]})

    def test_relation_rejects_unknown_points_and_bad_threshold(self):
        rel = self.client.get("/api/relations").json()["relations"][0]
        url = f"/api/relations/{rel['id']}"
        self.assertStatus(self.client.put(url, json={"source_point_id": 99999}), 404)
        self.assertStatus(self.client.put(url, json={"threshold": "x"}), 400)
        self.assertStatus(self.client.put(url, json={"condition_op": "=>"}), 400)
        self.assertStatus(self.client.put("/api/relations/99999", json={"threshold": 1}), 404)

    def test_tag_numeric_fields_return_400(self):
        self.assertStatus(self.client.post("/api/tags", json={
            "name": "hardening-deadband", "source": "manual", "deadband": "abc"}), 400)
        self.assertStatus(self.client.post("/api/tags", json={
            "name": "hardening-precision", "source": "manual", "precision": "x"}), 400)
        self.assertStatus(self.client.post("/api/tag-groups", json={
            "name": "hardening-group", "sort_order": "first"}), 400)


class TestOperationalSafety(_AppCase):
    def test_reset_is_not_reachable_with_get(self):
        self.assertEqual(self.client.get("/api/db/reset").status_code, 405)

    def test_backup_files_do_not_accumulate(self):
        def backups():
            return [f for f in os.listdir(main_mod.DATA_DIR) if "backup" in f]

        before = len(backups())
        for _ in range(3):
            r = self.client.get("/api/db/backup")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.content.startswith(b"SQLite format 3"))
            self.assertIn("fieldmon-backup-", r.headers["content-disposition"])
        self.assertEqual(len(backups()), before)

    def test_legacy_non_numeric_alarm_bound_does_not_silence_device(self):
        """검증 도입 전에 저장된 alarm_max='high' 같은 값이 있어도 프레임은 처리된다."""
        dev = next(d for d in self.devices() if d["slave_address"] == 1)
        point = next(p for p in self.points() if p["device_id"] == dev["id"])

        async def corrupt():
            await main_mod.STATE["db"].execute(
                "UPDATE data_points SET alarm_max='high' WHERE id=?", (point["id"],))
            await main_mod.STATE["db"].commit()
            await main_mod.refresh_cache()

        self.run_async(corrupt)
        frame = engine.build_frame(1, struct.pack("<HhH", 120, 500, 300))
        r = self.client.post("/api/serial/inject", json={"hex": frame.hex()})
        self.assertEqual(r.status_code, 200, r.text)
        self.client.put(f"/api/datapoints/{point['id']}", json={"alarm_max": 100})


class TestStaleQuality(_AppCase):
    def _tag_by_point(self, point_name):
        return next(t for t in self.client.get("/api/tags").json()["tags"]
                    if t["point_name"] == point_name)

    def test_silent_device_marks_point_tags_stale_until_next_frame(self):
        frame = engine.build_frame(1, struct.pack("<HhH", 120, 500, 300))
        self.assertEqual(self.client.post("/api/serial/inject", json={"hex": frame.hex()}).status_code, 200)
        tag = self._tag_by_point("베어링 온도")
        self.assertEqual(tag["quality"], "good")

        # 온라인 타임아웃이 지난 시점으로 판정 → stale (값은 마지막 값 유지)
        changed = tags_mod.mark_stale_tags(
            main_mod.STATE, time.time() + main_mod.ONLINE_TIMEOUT_S + 1, main_mod.ONLINE_TIMEOUT_S)
        self.assertTrue(changed)
        stale = self._tag_by_point("베어링 온도")
        self.assertEqual(stale["quality"], "stale")
        self.assertEqual(stale["value"], tag["value"])

        # 기기가 다시 보고하면 good 으로 복귀
        self.client.post("/api/serial/inject", json={"hex": frame.hex()})
        self.assertEqual(self._tag_by_point("베어링 온도")["quality"], "good")

    def test_dataset_switch_does_not_leak_previous_tag_values(self):
        frame = engine.build_frame(1, struct.pack("<HhH", 120, 880, 300))
        self.client.post("/api/serial/inject", json={"hex": frame.hex()})
        self.assertTrue(any(t["value"] is not None for t in self.client.get("/api/tags").json()["tags"]))

        self.client.post("/api/db/load-dataset", json={"name": "water", "confirm": True})
        tags = self.client.get("/api/tags").json()["tags"]
        point_tags = [t for t in tags if t["source"] == "point"]
        self.assertTrue(point_tags)
        self.assertTrue(all(t["value"] is None for t in point_tags), point_tags)
        self.assertEqual(main_mod.STATE["alarm_prev"], {})
        self.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})


class TestAlarmCooldownAfterBoot(_AppCase):
    """재부팅 직후(monotonic 시계 < cooldown)에도 첫 알람 액션은 실행되어야 한다."""

    def test_first_fire_is_not_blocked_by_low_uptime(self):
        from types import SimpleNamespace
        from unittest import mock

        from app import alarms as alarms_mod

        c = self.client
        src = c.post("/api/tags", json={"name": "boot-src", "source": "manual", "alarm_high": 10.0}).json()["id"]
        dst = c.post("/api/tags", json={"name": "boot-dst", "source": "manual"}).json()["id"]
        r = c.post("/api/alarm-rules", json={
            "name": "boot-rule", "tag_id": src, "trigger": "alarm", "action_type": "set_tag",
            "action_target": str(dst), "action_payload": "1", "cooldown_s": 3600})
        self.assertEqual(r.status_code, 200, r.text)
        c.post(f"/api/tags/{src}/value", json={"value": 1.0})
        time.sleep(0.6)   # 브로드캐스트 루프가 기준점(normal)을 잡을 시간

        # 부팅 후 5초 된 장비를 흉내 낸다 — alarms 모듈의 시계만 바꾼다 (이벤트 루프는 그대로)
        with mock.patch.object(alarms_mod, "time", SimpleNamespace(monotonic=lambda: 5.0)):
            c.post(f"/api/tags/{src}/value", json={"value": 30.0})
            deadline = time.time() + 5
            value = None
            while time.time() < deadline:
                value = next(t["value"] for t in c.get("/api/tags").json()["tags"] if t["id"] == dst)
                if value == 1.0:
                    break
                time.sleep(0.1)
        self.assertEqual(value, 1.0)


class TestStalePropagation(unittest.TestCase):
    """파생(수식) 태그는 입력 중 하나라도 stale 이면 stale 이 된다 (DB 불필요)."""

    def _state(self, quality):
        tags = [
            {"id": 1, "name": "A", "source": "point", "enabled": 1},
            {"id": 2, "name": "B", "source": "manual", "enabled": 1},
            {"id": 3, "name": "SUM", "source": "expression", "expression": "{A} + {B}", "enabled": 1},
        ]
        return {
            "tags": tags,
            "tag_state": {
                1: {"value": 10.0, "quality": quality, "alarm": "normal", "updated": 0.0},
                2: {"value": 5.0, "quality": "good", "alarm": "normal"},
            },
            "expr_plan": tags_mod.build_expression_plan(tags),
        }

    def _evaluate(self, state):
        import asyncio
        asyncio.run(tags_mod.evaluate_expression_tags(None, state, record=False))
        return state["tag_state"][3]

    def test_good_inputs_give_good_result(self):
        st = self._evaluate(self._state("good"))
        self.assertEqual((st["value"], st["quality"]), (15.0, "good"))

    def test_stale_input_propagates(self):
        st = self._evaluate(self._state("stale"))
        self.assertEqual((st["value"], st["quality"]), (15.0, "stale"))
        self.assertIsNone(st["error"])   # 수식 오류가 아니다

    def test_manual_tags_never_go_stale(self):
        state = self._state("good")
        state["tag_state"][2]["updated"] = 0.0
        tags_mod.mark_stale_tags(state, 1e9, 8.0)
        self.assertEqual(state["tag_state"][1]["quality"], "stale")
        self.assertEqual(state["tag_state"][2]["quality"], "good")


if __name__ == "__main__":
    unittest.main()
