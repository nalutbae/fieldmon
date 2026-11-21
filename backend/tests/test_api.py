"""FieldMon API 회귀 테스트 — FastAPI TestClient 기반 (httpx 필요).

실행: cd backend && . .venv/bin/activate && python -m unittest discover -s tests -v

실제 운영 DB를 건드리지 않도록 FIELDMON_DATA_DIR을 임시 디렉터리로 지정한다
(main.py가 import 시점에 DB 경로를 확정하므로 앱 import 전에 설정해야 한다).
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

_TMP_DATA = tempfile.mkdtemp(prefix="fieldmon-test-")
os.environ["FIELDMON_DATA_DIR"] = _TMP_DATA
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app import engine  # noqa: E402


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()          # lifespan 실행 (스키마 생성 + 시드 + 시뮬레이터 기동)
        # 테스트는 결정론적으로 — 시뮬레이터를 끄고 검증한다
        cls.client.post("/api/serial/simulator", json={"enabled": False})

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    # ---------- 기본 상태 ----------

    def test_health(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_seed_data_present(self):
        devices = self.client.get("/api/devices").json()["devices"]
        points = self.client.get("/api/datapoints").json()["data_points"]
        relations = self.client.get("/api/relations").json()["relations"]
        self.assertEqual(len(devices), 10)
        self.assertEqual(len(points), 22)      # 시드: 10대 기기 / 22 포인트 / 4 관계
        self.assertEqual(len(relations), 4)

    def test_stats_shape(self):
        data = self.client.get("/api/stats").json()
        for key in ("total_packets", "devices_online", "devices_total",
                    "relations_active", "simulator", "alarms",
                    "telemetry_logs", "last_packet_ts"):
            self.assertIn(key, data)

    def test_websocket_snapshot(self):
        """WS 첫 프레임이 스냅샷이며 F1 프런트가 기대하는 키를 모두 담고 있어야 한다."""
        with self.client.websocket_connect("/ws/telemetry") as ws:
            snap = ws.receive_json()
        self.assertEqual(snap["type"], "snapshot")
        for key in ("ts", "devices", "active_relations", "packets",
                    "total_packets", "simulator", "uptime_s"):
            self.assertIn(key, snap)
        self.assertEqual(len(snap["devices"]), 10)
        dev = snap["devices"][0]
        for key in ("id", "slave_address", "name", "description", "pos_x", "pos_y",
                    "pos_z", "mesh_id", "online", "last_seen", "values", "alarms"):
            self.assertIn(key, dev)

    def test_packet_carries_parsed_values(self):
        """패킷은 해석값 목록(values)을 함께 실어 나간다 — 콘솔 '해석' 열의 데이터 원본.

        기존 키(ts/device/slave/hex/summary)는 그대로 유지되어야 하고,
        values 항목은 name/value/unit/alarm 4개 키를 갖는다.
        """
        # slave 1 (사출성형 펌프 A) — 포인트 3개 (토출 압력/베어링 온도/모터 전류)
        frame = engine.build_frame(1, b"\x00\x00\x00\x00\x00\x00")
        r = self.client.post("/api/serial/inject", json={"hex": frame.hex()})
        self.assertEqual(r.status_code, 200, r.text)

        with self.client.websocket_connect("/ws/telemetry") as ws:
            snap = ws.receive_json()
        packets = [p for p in snap["packets"] if p["slave"] == 1]
        self.assertTrue(packets, "slave 1 패킷이 스냅샷에 없다")

        pkt = packets[0]
        for key in ("ts", "device", "slave", "hex", "summary", "values"):
            self.assertIn(key, pkt)
        self.assertTrue(pkt["values"], "values 가 비어 있다")
        for item in pkt["values"]:
            self.assertEqual(set(item.keys()), {"name", "value", "unit", "alarm"})
        self.assertEqual(
            [v["name"] for v in pkt["values"]],
            ["토출 압력", "베어링 온도", "모터 전류"],
        )
        # 요약 문자열은 기존 그대로 앞 3개 값 (회귀 방지)
        self.assertIn("토출 압력=", pkt["summary"])

    # ---------- 입력 검증 (500 으로 새지 않아야 한다) ----------

    def test_device_missing_required_field_returns_400(self):
        """회귀 테스트: KeyError → 500 으로 새던 버그."""
        r = self.client.post("/api/devices", json={"name": "주소없음"})
        self.assertEqual(r.status_code, 400)

    def test_device_slave_out_of_range_returns_400(self):
        r = self.client.post("/api/devices", json={"slave_address": 999, "name": "범위초과"})
        self.assertEqual(r.status_code, 400)

    def test_duplicate_slave_returns_409(self):
        r = self.client.post("/api/devices", json={"slave_address": 1, "name": "중복"})
        self.assertEqual(r.status_code, 409)

    def test_unknown_data_type_returns_400(self):
        """회귀 테스트: 미지원 타입이 저장되면 그 기기의 프레임 조립이 깨져
        기기 한 대가 침묵한다 (검출은 API 계층에서)."""
        r = self.client.post("/api/datapoints", json={
            "device_id": 1, "name": "타입오류", "byte_index": 20,
            "byte_length": 2, "data_type": "WAT",
        })
        self.assertEqual(r.status_code, 400)

    def test_data_type_byte_length_mismatch_returns_400(self):
        r = self.client.post("/api/datapoints", json={
            "device_id": 1, "name": "길이불일치", "byte_index": 20,
            "byte_length": 3, "data_type": "UINT16",
        })
        self.assertEqual(r.status_code, 400)

    def test_datapoint_with_unknown_device_returns_404(self):
        r = self.client.post("/api/datapoints", json={
            "device_id": 99999, "name": "없는기기", "byte_index": 0,
            "byte_length": 2, "data_type": "UINT16",
        })
        self.assertEqual(r.status_code, 404)

    def test_relation_with_unknown_point_returns_404(self):
        r = self.client.post("/api/relations", json={
            "source_point_id": 99999, "target_point_id": 4,
            "condition_op": ">", "threshold": 1,
        })
        self.assertEqual(r.status_code, 404)

    def test_relation_with_invalid_operator_returns_400(self):
        r = self.client.post("/api/relations", json={
            "source_point_id": 1, "target_point_id": 4,
            "condition_op": "~", "threshold": 1,
        })
        self.assertEqual(r.status_code, 400)

    def test_update_missing_device_returns_404(self):
        self.assertEqual(self.client.put("/api/devices/99999", json={"name": "없음"}).status_code, 404)
        self.assertEqual(self.client.delete("/api/devices/99999").status_code, 404)

    def test_update_missing_point_returns_404(self):
        self.assertEqual(self.client.put("/api/datapoints/99999", json={"name": "없음"}).status_code, 404)
        self.assertEqual(self.client.delete("/api/datapoints/99999").status_code, 404)

    def test_update_missing_relation_returns_404(self):
        self.assertEqual(self.client.put("/api/relations/99999", json={"threshold": 1}).status_code, 404)
        self.assertEqual(self.client.delete("/api/relations/99999").status_code, 404)

    def test_serial_config_rejects_bad_values(self):
        self.assertEqual(
            self.client.put("/api/serial/config", json={"parity": "Z"}).status_code, 400)
        self.assertEqual(
            self.client.put("/api/serial/config", json={"baudrate": 10}).status_code, 400)
        self.assertEqual(
            self.client.put("/api/serial/config", json={}).status_code, 400)

    # ---------- CRUD 왕복 ----------

    def test_device_crud_round_trip(self):
        created = self.client.post("/api/devices", json={
            "slave_address": 210, "name": "왕복 테스트 기기", "description": "tmp",
        })
        self.assertEqual(created.status_code, 200)
        dev_id = created.json()["id"]
        self.assertEqual(
            self.client.put(f"/api/devices/{dev_id}", json={"name": "수정됨"}).status_code, 200)
        names = [d["name"] for d in self.client.get("/api/devices").json()["devices"]]
        self.assertIn("수정됨", names)
        self.assertEqual(self.client.delete(f"/api/devices/{dev_id}").status_code, 200)
        names = [d["name"] for d in self.client.get("/api/devices").json()["devices"]]
        self.assertNotIn("수정됨", names)

    def test_datapoint_crud_round_trip(self):
        created = self.client.post("/api/datapoints", json={
            "device_id": 1, "name": "왕복 테스트 포인트", "byte_index": 12,
            "byte_length": 2, "data_type": "UINT16", "scale": 0.1, "unit": "bar",
        })
        self.assertEqual(created.status_code, 200)
        pt_id = created.json()["id"]
        self.assertEqual(
            self.client.put(f"/api/datapoints/{pt_id}", json={"alarm_max": 42}).status_code, 200)
        pt = next(p for p in self.client.get("/api/datapoints").json()["data_points"]
                  if p["id"] == pt_id)
        self.assertEqual(pt["alarm_max"], 42)
        self.assertEqual(self.client.delete(f"/api/datapoints/{pt_id}").status_code, 200)

    def test_alarm_bounds_can_be_cleared_with_null(self):
        """Tab2 매퍼에서 알람 경계를 해제할 수 있어야 한다."""
        created = self.client.post("/api/datapoints", json={
            "device_id": 1, "name": "알람 해제 테스트", "byte_index": 14,
            "byte_length": 2, "data_type": "UINT16", "alarm_max": 10,
        })
        pt_id = created.json()["id"]
        r = self.client.put(f"/api/datapoints/{pt_id}", json={"alarm_max": None})
        self.assertEqual(r.status_code, 200)
        pt = next(p for p in self.client.get("/api/datapoints").json()["data_points"]
                  if p["id"] == pt_id)
        self.assertIsNone(pt["alarm_max"])
        self.client.delete(f"/api/datapoints/{pt_id}")

    def test_relation_crud_round_trip(self):
        created = self.client.post("/api/relations", json={
            "source_point_id": 1, "target_point_id": 4, "condition_op": ">",
            "threshold": 10.0, "description": "왕복 테스트",
        })
        self.assertEqual(created.status_code, 200)
        rel_id = created.json()["id"]
        self.assertEqual(
            self.client.put(f"/api/relations/{rel_id}", json={"threshold": 20.0}).status_code, 200)
        rel = next(r for r in self.client.get("/api/relations").json()["relations"]
                   if r["id"] == rel_id)
        self.assertEqual(rel["threshold"], 20.0)
        self.assertEqual(self.client.delete(f"/api/relations/{rel_id}").status_code, 200)

    # ---------- 패킷 주입 ----------

    def test_inject_valid_frame(self):
        frame = engine.build_frame(1, bytes([0x00, 0x64]))
        r = self.client.post("/api/serial/inject", json={"hex": frame.hex(" ").upper()})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_inject_bad_hex_returns_400(self):
        self.assertEqual(self.client.post("/api/serial/inject", json={"hex": "ZZZZ"}).status_code, 400)

    def test_inject_bad_crc_returns_400(self):
        """CRC가 틀린 프레임은 '주입 성공'으로 보고되면 안 된다."""
        r = self.client.post("/api/serial/inject", json={"hex": "7E 01 03 02 00 64 FF FF 7E"})
        self.assertEqual(r.status_code, 400)

    def test_inject_unknown_slave_returns_400(self):
        frame = engine.build_frame(99, bytes([0x00, 0x64]))
        r = self.client.post("/api/serial/inject", json={"hex": frame.hex(" ").upper()})
        self.assertEqual(r.status_code, 400)

    # ---------- DB 관리 ----------

    def test_backup_supports_get_and_post(self):
        """프런트(Tab5)는 GET으로 파일 다운로드를 한다."""
        self.assertEqual(self.client.get("/api/db/backup").status_code, 200)
        self.assertEqual(self.client.post("/api/db/backup").status_code, 200)

    def test_db_reset_restores_seed_and_clears_state(self):
        self.client.post("/api/devices", json={"slave_address": 211, "name": "초기화 전 기기"})
        before = self.client.get("/api/devices").json()["devices"]
        self.assertEqual(len(before), 11)

        r = self.client.post("/api/db/reset")
        self.assertEqual(r.status_code, 200)

        after = self.client.get("/api/devices").json()["devices"]
        self.assertEqual(len(after), 10)
        self.assertEqual([d["id"] for d in after], list(range(1, 11)))  # id 재현성
        self.assertEqual(self.client.get("/api/stats").json()["total_packets"], 0)
        self.assertEqual(self.client.get("/api/logs").json()["logs"], [])


if __name__ == "__main__":
    unittest.main()
