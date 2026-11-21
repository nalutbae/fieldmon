"""알람 액션(T3) 테스트 — 전이 감지 · 쿨다운 · 웹훅(모킹) · set_tag · CRUD/검증.

실행: cd backend && . .venv/bin/activate && python -m pytest tests/test_alarms.py -v
"""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("FIELDMON_DATA_DIR", tempfile.mkdtemp(prefix="fieldmon-alarm-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import alarms as alarms_mod  # noqa: E402
from app.main import app  # noqa: E402

SUFFIX = str(int(time.time() * 1000))[-6:]


def uniq(prefix: str) -> str:
    return f"{prefix}-{SUFFIX}-{time.monotonic_ns() % 100000}"


class TestTriggerMatches(unittest.TestCase):
    def test_alarm_trigger(self):
        self.assertTrue(alarms_mod.trigger_matches("alarm", "normal", "alarm"))
        self.assertTrue(alarms_mod.trigger_matches("alarm", "warning", "alarm"))
        self.assertFalse(alarms_mod.trigger_matches("alarm", "alarm", "alarm"))
        self.assertFalse(alarms_mod.trigger_matches("alarm", "normal", "warning"))

    def test_warning_trigger(self):
        self.assertTrue(alarms_mod.trigger_matches("warning", "normal", "warning"))
        self.assertTrue(alarms_mod.trigger_matches("warning", "normal", "alarm"))
        self.assertFalse(alarms_mod.trigger_matches("warning", "warning", "alarm"))
        self.assertFalse(alarms_mod.trigger_matches("warning", "alarm", "warning"))

    def test_recovered_trigger(self):
        self.assertTrue(alarms_mod.trigger_matches("recovered", "alarm", "normal"))
        self.assertTrue(alarms_mod.trigger_matches("recovered", "warning", "normal"))
        self.assertFalse(alarms_mod.trigger_matches("recovered", "normal", "normal"))

    def test_any_trigger(self):
        self.assertTrue(alarms_mod.trigger_matches("any", "normal", "warning"))
        self.assertTrue(alarms_mod.trigger_matches("any", "alarm", "normal"))
        self.assertFalse(alarms_mod.trigger_matches("any", "normal", "normal"))


class TestAlarmApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})
        # 소스(manual, alarm_high=10/warn_high=5) + 타깃(manual) 태그
        r = cls.client.post("/api/tags", json={
            "name": uniq("alsrc"), "source": "manual", "kind": "analog",
            "alarm_high": 10.0, "warn_high": 5.0, "deadband": 0.5,
        })
        assert r.status_code == 200, r.text
        cls.src_id = r.json()["id"]
        r = cls.client.post("/api/tags", json={
            "name": uniq("aldst"), "source": "manual", "kind": "analog",
        })
        assert r.status_code == 200, r.text
        cls.dst_id = r.json()["id"]

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def _wait_for(self, predicate, timeout=5.0, interval=0.1):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return True
            time.sleep(interval)
        return False

    def _set_value(self, tag_id, value):
        r = self.client.post(f"/api/tags/{tag_id}/value", json={"value": value})
        self.assertEqual(r.status_code, 200, r.text)

    # ---------- 규칙 검증 ----------

    def test_webhook_url_scheme_rejected(self):
        r = self.client.post("/api/alarm-rules", json={
            "name": uniq("badhook"), "tag_id": self.src_id, "trigger": "alarm",
            "action_type": "webhook", "action_target": "ftp://example.com/x",
        })
        self.assertEqual(r.status_code, 400)

    def test_set_tag_requires_manual_target(self):
        # 소스 태그 자신을 대상으로 → 400
        r = self.client.post("/api/alarm-rules", json={
            "name": uniq("selfref"), "tag_id": self.src_id, "trigger": "alarm",
            "action_type": "set_tag", "action_target": str(self.src_id), "action_payload": "1",
        })
        self.assertEqual(r.status_code, 400)

    def test_set_tag_missing_target(self):
        r = self.client.post("/api/alarm-rules", json={
            "name": uniq("notag"), "tag_id": self.src_id, "trigger": "alarm",
            "action_type": "set_tag", "action_target": "999999999", "action_payload": "1",
        })
        self.assertEqual(r.status_code, 404)

    def test_invalid_trigger_and_cooldown(self):
        r = self.client.post("/api/alarm-rules", json={
            "name": uniq("badtrig"), "tag_id": self.src_id, "trigger": "bogus",
            "action_type": "webhook", "action_target": "http://example.com/hook",
        })
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/alarm-rules", json={
            "name": uniq("badcd"), "tag_id": self.src_id, "trigger": "alarm",
            "action_type": "webhook", "action_target": "http://example.com/hook",
            "cooldown_s": -5,
        })
        self.assertEqual(r.status_code, 400)

    # ---------- 웹훅 발화 + 이벤트 ----------

    def test_webhook_fires_on_alarm_transition(self):
        name = uniq("whook")
        r = self.client.post("/api/alarm-rules", json={
            "name": name, "tag_id": self.src_id, "trigger": "alarm",
            "action_type": "webhook", "action_target": "http://hooks.example.com/fieldmon",
            "cooldown_s": 0,
        })
        self.assertEqual(r.status_code, 200, r.text)
        rule_id = r.json()["id"]

        with mock.patch.object(alarms_mod, "_post_json", return_value="ok (HTTP 200)") as post:
            # 정상 → 경고 → 알람 순서로 올린다
            self._set_value(self.src_id, 7.0)   # warning 진입 (webhook 트리거=alarm 이므로 미발화)
            time.sleep(0.5)
            self._set_value(self.src_id, 25.0)  # alarm 진입
            ok = self._wait_for(lambda: post.called, timeout=5.0)
            self.assertTrue(ok, "알람 진입 시 웹훅이 호출되어야 한다")
            args = post.call_args[0]
            self.assertEqual(args[0], "http://hooks.example.com/fieldmon")
            self.assertEqual(args[1]["to"], "alarm")
            self.assertEqual(args[1]["tag"], self._src_name())

        # 이력 확인
        ev = self.client.get("/api/alarm-events", params={"tag_id": self.src_id, "limit": 10}).json()["events"]
        self.assertTrue(any(e["to_alarm"] == "alarm" for e in ev))
        acts = self.client.get("/api/alarm-actions", params={"rule_id": rule_id, "limit": 10}).json()["actions"]
        self.assertTrue(any(a["result"].startswith("ok") for a in acts))

        # 규칙 상세에 마지막 발화 정보가 채워졌는지
        rules = self.client.get("/api/alarm-rules").json()["rules"]
        rule = next(x for x in rules if x["id"] == rule_id)
        self.assertTrue(rule["last_fired_at"])
        self.assertTrue(rule["last_result"].startswith("ok"))

        # 정리: 규칙 삭제
        self.assertEqual(self.client.delete(f"/api/alarm-rules/{rule_id}").status_code, 200)

    def _src_name(self):
        tags = self.client.get("/api/tags").json()["tags"]
        return next(t["name"] for t in tags if t["id"] == self.src_id)

    # ---------- set_tag 액션 + 쿨다운 ----------

    def test_set_tag_action_and_cooldown(self):
        name = uniq("settag")
        r = self.client.post("/api/alarm-rules", json={
            "name": name, "tag_id": self.src_id, "trigger": "alarm",
            "action_type": "set_tag", "action_target": str(self.dst_id),
            "action_payload": "1", "cooldown_s": 3600,
        })
        self.assertEqual(r.status_code, 200, r.text)
        rule_id = r.json()["id"]

        # 복귀(normal) → 알람 진입
        self._set_value(self.src_id, 1.0)
        time.sleep(0.6)
        self._set_value(self.src_id, 30.0)
        ok = self._wait_for(lambda: self._dst_value() == 1.0, timeout=5.0)
        self.assertTrue(ok, "set_tag 액션이 대상 수동 태그를 1로 써야 한다")

        # 쿨다운 내 재발화 억제: 복귀 후 재진입해도 액션이 다시 실행되지 않아야 함
        self._set_value(self.src_id, 1.0)   # normal 복귀
        time.sleep(0.6)
        self._set_value(self.dst_id, 0.0)   # 대상(수동 태그) 값을 0으로 리셋
        time.sleep(0.6)
        self._set_value(self.src_id, 30.0)  # 다시 알람
        time.sleep(1.0)
        self.assertEqual(self._dst_value(), 0.0, "쿨다운 중에는 set_tag 가 다시 실행되면 안 된다")

        self.assertEqual(self.client.delete(f"/api/alarm-rules/{rule_id}").status_code, 200)

    def _dst_value(self):
        tags = self.client.get("/api/tags").json()["tags"]
        return next(t.get("value") for t in tags if t["id"] == self.dst_id)

    # ---------- 수동 테스트 발화 ----------

    def test_manual_test_fire(self):
        r = self.client.post("/api/alarm-rules", json={
            "name": uniq("manual"), "tag_id": self.src_id, "trigger": "alarm",
            "action_type": "set_tag", "action_target": str(self.dst_id),
            "action_payload": "7", "cooldown_s": 3600,
        })
        rule_id = r.json()["id"]
        r = self.client.post(f"/api/alarm-rules/{rule_id}/test")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(self._dst_value(), 7.0)
        # test=1 로 기록됐는지 확인
        acts = self.client.get("/api/alarm-actions", params={"rule_id": rule_id}).json()["actions"]
        self.assertTrue(any(a["test"] for a in acts))
        self.client.delete(f"/api/alarm-rules/{rule_id}")

    def test_rule_crud_roundtrip(self):
        r = self.client.post("/api/alarm-rules", json={
            "name": uniq("crud"), "tag_id": self.src_id, "trigger": "any",
            "action_type": "webhook", "action_target": "https://example.com/h",
            "cooldown_s": 30, "enabled": False,
        })
        self.assertEqual(r.status_code, 200, r.text)
        rid = r.json()["id"]
        self.assertFalse(r.json()["enabled"])
        r = self.client.patch(f"/api/alarm-rules/{rid}", json={"enabled": True, "cooldown_s": 45})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["enabled"])
        self.assertEqual(r.json()["cooldown_s"], 45)
        self.assertEqual(self.client.delete(f"/api/alarm-rules/{rid}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/alarm-rules/{rid}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
