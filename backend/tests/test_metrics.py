"""FieldMon 관측성 회귀 테스트 — /metrics 엔드포인트 + 구조화 프레임 로그.

실행: cd backend && . .venv/bin/activate && python -m unittest discover -s tests -v

기존 test_api.py 와 동일하게 FIELDMON_DATA_DIR 을 임시 디렉터리로 지정해
운영 DB 를 건드리지 않는다.
"""

import io
import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path

_TMP_DATA = tempfile.mkdtemp(prefix="fieldmon-metrics-test-")
os.environ["FIELDMON_DATA_DIR"] = _TMP_DATA
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app import engine, metrics  # noqa: E402


class TestMetricsEndpoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    # ---------- /metrics 파싱 헬퍼 ----------

    @staticmethod
    def _series(body: str) -> dict[str, float]:
        """exposition 텍스트 → {series 이름: 값}. (라벨이 붙은 카운터/게이지만)"""
        out: dict[str, float] = {}
        for line in body.splitlines():
            if not line or line.startswith("#"):
                continue
            name, _, raw = line.rpartition(" ")
            try:
                out[name] = float(raw)
            except ValueError:
                continue
        return out

    # ---------- 엔드포인트 ----------

    def test_metrics_content_type_is_prometheus_text(self):
        r = self.client.get("/metrics")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/plain", r.headers["content-type"])
        # Prometheus exposition 형식: '# HELP' / '# TYPE' 헤더가 있어야 한다
        self.assertIn("# HELP", r.text)
        self.assertIn("# TYPE", r.text)

    def test_metrics_exposes_all_declared_series(self):
        r = self.client.get("/metrics")
        body = r.text
        for name in (
            "fieldmon_packets_total",
            "fieldmon_packet_errors_total",
            "fieldmon_alarms_active",
            "fieldmon_relations_active",
            "fieldmon_device_online",
            "fieldmon_simulator_enabled",
            "fieldmon_serial_connected",
        ):
            self.assertIn(name, body, f"{name} 지표가 /metrics 에 없음")

    def test_error_counter_series_present_even_without_errors(self):
        """에러가 한 번도 없어도 에러 카운터 시계열이 0 으로 노출되어야 한다.

        Prometheus 는 자식(시계열)이 없는 카운터를 통째로 숨기기 때문에,
        0 값 자식을 미리 만들어두지 않으면 '에러율' 그래프가 No data 가 된다.
        """
        body = self.client.get("/metrics").text
        for reason in ("parse_error", "unknown_slave"):
            self.assertIn(
                f'fieldmon_packet_errors_total{{reason="{reason}"}}',
                body,
                f"reason={reason} 시계열이 없어 에러율을 그릴 수 없다",
            )

    # ---------- 프레임 처리 → 지표 갱신 ----------

    def test_process_frame_increments_packets_counter(self):
        """정상 프레임을 넣으면 fieldmon_packets_total{device,slave} 가 1 증가한다."""
        frame = engine.build_frame(1, b"\x01\x02")
        before = self._series(self.client.get("/metrics").text)
        r = self.client.post("/api/serial/inject", json={"hex": frame.hex()})
        self.assertEqual(r.status_code, 200, r.text)
        after = self._series(self.client.get("/metrics").text)

        matched_before = sum(v for k, v in before.items() if k.startswith("fieldmon_packets_total{"))
        matched_after = sum(v for k, v in after.items() if k.startswith("fieldmon_packets_total{"))
        self.assertEqual(matched_after - matched_before, 1.0, after)
        self.assertTrue(any('slave="1"' in k for k in after), after)

    def test_bad_frame_increments_error_counter(self):
        before = self.client.get("/metrics").text
        r = self.client.post("/api/serial/inject", json={"hex": "DEADBEEF"})
        self.assertEqual(r.status_code, 400)
        after = self.client.get("/metrics").text
        self.assertIn('fieldmon_packet_errors_total{reason="parse_error"}', after)
        self.assertNotEqual(before, after)

    def test_unknown_slave_increments_error_counter(self):
        frame = engine.build_frame(200, b"\x01\x02")  # 등록되지 않은 슬레이브
        r = self.client.post("/api/serial/inject", json={"hex": frame.hex()})
        self.assertEqual(r.status_code, 400)
        after = self.client.get("/metrics").text
        self.assertIn('fieldmon_packet_errors_total{reason="unknown_slave"}', after)

    def test_gauges_present_after_snapshot(self):
        self.client.get("/api/stats")
        body = self.client.get("/metrics").text
        self.assertIn("fieldmon_relations_active", body)
        self.assertIn("fieldmon_simulator_enabled", body)
        self.assertIn("fieldmon_serial_connected", body)
        self.assertIn("fieldmon_device_online{", body)
        self.assertIn("fieldmon_alarms_active{", body)

    def test_device_online_reflects_last_seen(self):
        frame = engine.build_frame(1, b"\x01\x02")
        self.client.post("/api/serial/inject", json={"hex": frame.hex()})
        body = self.client.get("/metrics").text
        online_lines = [ln for ln in body.splitlines() if ln.startswith("fieldmon_device_online{")]
        self.assertTrue(online_lines)
        self.assertTrue(any(ln.rstrip().endswith(" 1.0") for ln in online_lines), online_lines)

    def test_stale_device_series_removed_after_device_deleted(self):
        """삭제된 기기의 시계열은 남지 않아야 한다 (cardinality 누수 방지)."""
        state = {
            "cache": {"devices": [{"id": 1, "name": "고장난 기기"}]},
            "latest": {},
            "active_relations": set(),
            "simulator": None,
            "serial_reader": None,
        }
        metrics.set_device_online("고장난 기기", True)
        metrics.set_alarms("고장난 기기", 3)
        # 이제 캐시에서 기기가 사라졌다고 가정하고 게이지 갱신
        state["cache"]["devices"] = []
        metrics.refresh_gauges(state)
        body = self.client.get("/metrics").text
        self.assertNotIn("고장난 기기", body, "삭제된 기기의 시계열이 남아 있다")


class TestFrameLogging(unittest.TestCase):
    """구조화 프레임 로그 — JSON 1줄, 필드 키, FIELDMON_LOG_FRAMES on/off."""

    def _capture(self, fn):
        """fieldmon.frame 로거 출력을 캡처한다."""
        logger = metrics.FRAME_LOGGER
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(metrics._JsonLineFormatter())
        logger.addHandler(handler)
        prev_level = logger.level
        logger.setLevel(logging.INFO)
        try:
            fn()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(prev_level)
        return stream.getvalue()

    def test_log_frame_emits_single_json_line(self):
        out = self._capture(lambda: metrics.log_frame(
            slave=3, device="펌프 A", hex_str="7E 01 03", summary="토출 압력=12.5bar",
            alarm=False, crc_ok=True,
        ))
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, out)
        payload = json.loads(lines[0])
        self.assertEqual(
            set(payload), {"ts", "slave", "device", "hex", "summary", "alarm", "crc_ok"}
        )
        self.assertEqual(payload["slave"], 3)
        self.assertEqual(payload["device"], "펌프 A")
        self.assertTrue(payload["crc_ok"])
        self.assertFalse(payload["alarm"])

    def test_log_frame_error_emits_crc_ok_false(self):
        out = self._capture(lambda: metrics.log_frame_error(
            raw_hex="DE AD BE EF", reason="형식 오류 또는 CRC 불일치", slave=7, crc_ok=False,
        ))
        payload = json.loads([ln for ln in out.splitlines() if ln.strip()][0])
        self.assertFalse(payload["crc_ok"])
        self.assertEqual(payload["slave"], 7)
        self.assertIsNone(payload["device"])

    def test_log_frames_disabled_emits_nothing(self):
        prev = metrics.LOG_FRAMES_ENABLED
        metrics.LOG_FRAMES_ENABLED = False
        try:
            out = self._capture(lambda: metrics.log_frame(
                slave=1, device="d", hex_str="00", summary="s", alarm=False, crc_ok=True,
            ))
        finally:
            metrics.LOG_FRAMES_ENABLED = prev
        self.assertEqual(out.strip(), "")

    def test_log_frame_sampling_emits_every_nth(self):
        prev_enabled = metrics.LOG_FRAMES_ENABLED
        prev_sample = metrics.LOG_FRAME_SAMPLE
        metrics.LOG_FRAMES_ENABLED = True
        metrics.LOG_FRAME_SAMPLE = 3
        try:
            def emit_many():
                for i in range(9):
                    metrics.log_frame(
                        slave=i, device="d", hex_str="00", summary="s",
                        alarm=False, crc_ok=True,
                    )
            out = self._capture(emit_many)
        finally:
            metrics.LOG_FRAMES_ENABLED = prev_enabled
            metrics.LOG_FRAME_SAMPLE = prev_sample
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 3, lines)


if __name__ == "__main__":
    unittest.main()
