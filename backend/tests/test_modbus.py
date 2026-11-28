"""프로토콜 일반화 테스트 — Modbus RTU/TCP 폴링 · 바이트 순서 · 비트 추출.

- 코덱: Modbus 규격 예제 프레임, 예외 응답, CRC/길이/트랜잭션 검증
- 바이트 순서: ABCD/CDAB/BADC/DCBA 기준 벡터, 16비트 규칙, bit_index
- 마스터: 가상 슬레이브(TCP 서버 · 가상 RTU 포트)와 실제로 통신
- 앱 통합: 설정만 바꿔 Modbus TCP/RTU 로 수신 → 디코딩·패킷·상태까지 확인
- API 검증 · DB 마이그레이션 · 데이터셋 검증기

실행: cd backend && python -m unittest tests.test_modbus -v
"""

import asyncio
import os
import sqlite3
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("FIELDMON_DATA_DIR", tempfile.mkdtemp(prefix="fieldmon-modbus-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbmod  # noqa: E402
from app import engine  # noqa: E402
from app import main as main_mod  # noqa: E402
from app.datasets.base import build_dataset, dev, pt, wave  # noqa: E402
from app.drivers import DriverHooks, PollRequest, modbus  # noqa: E402
from app.drivers.modbus_master import ModbusRtuMaster, ModbusTcpMaster  # noqa: E402
from app.drivers.modbus_slave import ModbusSlaveModel, VirtualRtuPort  # noqa: E402
from app.main import app  # noqa: E402


# ====================================================================== 코덱

class TestModbusCodec(unittest.TestCase):
    def test_spec_example_request(self):
        # Modbus over Serial Line 규격 예제: slave 17, 레지스터 107 부터 3개
        self.assertEqual(modbus.build_rtu_request(0x11, 3, 107, 3).hex(" ").upper(),
                         "11 03 00 6B 00 03 76 87")
        self.assertEqual(modbus.build_rtu_request(1, 3, 0, 10).hex(" ").upper(),
                         "01 03 00 00 00 0A C5 CD")

    def test_rtu_response_round_trip(self):
        data = struct.pack(">HHH", 0x022B, 0x0000, 0x0064)
        adu = modbus.pack_rtu(0x11, modbus.build_read_response_pdu(3, data))
        self.assertEqual(len(adu), modbus.rtu_response_length(3, 3))
        self.assertEqual(modbus.parse_rtu_response(adu, 0x11, 3, 3), data)

    def test_rtu_response_rejections(self):
        good = modbus.pack_rtu(1, modbus.build_read_response_pdu(3, b"\x00\x01"))
        bad_crc = good[:-1] + bytes([good[-1] ^ 0xFF])
        with self.assertRaisesRegex(modbus.ModbusError, "CRC"):
            modbus.parse_rtu_response(bad_crc, 1, 3, 1)
        with self.assertRaisesRegex(modbus.ModbusError, "주소 불일치"):
            modbus.parse_rtu_response(good, 2, 3, 1)
        with self.assertRaisesRegex(modbus.ModbusError, "데이터 길이"):
            modbus.parse_rtu_response(good, 1, 3, 2)
        with self.assertRaisesRegex(modbus.ModbusError, "기능 코드"):
            modbus.parse_rtu_response(good, 1, 4, 1)

    def test_exception_response_carries_code(self):
        adu = modbus.pack_rtu(1, modbus.build_exception_pdu(3, 0x02))
        with self.assertRaises(modbus.ModbusError) as ctx:
            modbus.parse_rtu_response(adu, 1, 3, 1)
        self.assertEqual(ctx.exception.exception_code, 0x02)
        self.assertIn("Illegal Data Address", str(ctx.exception))

    def test_tcp_round_trip_and_transaction_check(self):
        req = modbus.build_tcp_request(0x1234, 5, 4, 10, 2)
        self.assertEqual(req.hex(" ").upper(), "12 34 00 00 00 06 05 04 00 0A 00 02")
        resp = modbus.pack_tcp(0x1234, 5, modbus.build_read_response_pdu(4, b"\x00\x01\x00\x02"))
        self.assertEqual(modbus.parse_tcp_response(resp, 0x1234, 5, 4, 2), b"\x00\x01\x00\x02")
        with self.assertRaisesRegex(modbus.ModbusError, "트랜잭션"):
            modbus.parse_tcp_response(resp, 0x1235, 5, 4, 2)

    def test_bit_function_data_length(self):
        self.assertEqual(modbus.data_length(1, 9), 2)
        self.assertEqual(modbus.data_length(3, 9), 18)

    def test_request_limits(self):
        modbus.validate_request(3, 0, 125)
        modbus.validate_request(1, 0, 2000)
        for args in ((3, 0, 126), (1, 0, 2001), (5, 0, 1), (3, 65535, 2), (3, 0, 0)):
            with self.assertRaises(ValueError, msg=args):
                modbus.validate_request(*args)


# ====================================================================== 바이트 순서 · 비트

class TestByteOrder(unittest.TestCase):
    # FLOAT32 123.456 = 0x42F6E979
    VECTORS = {"ABCD": "42 f6 e9 79", "CDAB": "e9 79 42 f6", "BADC": "f6 42 79 e9", "DCBA": "79 e9 f6 42"}

    def test_float32_reference_vectors(self):
        for order, wire in self.VECTORS.items():
            raw = bytes.fromhex(wire)
            self.assertAlmostEqual(engine.decode_value(raw, "FLOAT32", order), 123.456, places=3, msg=order)
            self.assertEqual(engine.encode_value(123.456, "FLOAT32", 1.0, order), raw, order)

    def test_int32_orders_round_trip(self):
        for order in self.VECTORS:
            for v in (-123456789, 0, 2147483647):
                raw = engine.encode_value(v, "INT32", 1.0, order)
                self.assertEqual(engine.decode_value(raw, "INT32", order), v, (order, v))

    def test_16bit_uses_byte_order_within_word(self):
        self.assertEqual(engine.decode_value(b"\x01\x02", "UINT16", "ABCD"), 0x0102)
        self.assertEqual(engine.decode_value(b"\x01\x02", "UINT16", "CDAB"), 0x0102)
        self.assertEqual(engine.decode_value(b"\x01\x02", "UINT16", "DCBA"), 0x0201)
        self.assertEqual(engine.decode_value(b"\x01\x02", "UINT16", "BADC"), 0x0201)

    def test_default_is_little_endian_for_backward_compatibility(self):
        self.assertEqual(engine.decode_value(b"\x01\x02", "UINT16"), 0x0201)

    def test_bit_index_reads_status_word_bits(self):
        word = b"\x02\x01"          # ABCD → 0x0201 → 비트 0 과 9 가 1
        bits = [engine.decode_value(word, "UINT16", "ABCD", i) for i in range(16)]
        self.assertEqual([i for i, b in enumerate(bits) if b], [0, 9])
        with self.assertRaises(ValueError):
            engine.decode_value(word, "UINT16", "ABCD", 16)
        with self.assertRaises(ValueError):
            engine.decode_value(b"\x00\x00\x00\x00", "FLOAT32", "ABCD", 0)

    def test_assemble_payload_keeps_shared_bits(self):
        points = [
            {"name": "word", "byte_index": 0, "byte_length": 2, "data_type": "UINT16",
             "scale": 1.0, "byte_order": "ABCD", "bit_index": None},
            {"name": "b3", "byte_index": 0, "byte_length": 2, "data_type": "UINT16",
             "scale": 1.0, "byte_order": "ABCD", "bit_index": 3},
            {"name": "b12", "byte_index": 0, "byte_length": 2, "data_type": "UINT16",
             "scale": 1.0, "byte_order": "ABCD", "bit_index": 12},
        ]
        values = {"word": 0x0001, "b3": 1, "b12": 1}
        payload = engine.assemble_payload(points, lambda p: values[p["name"]])
        self.assertEqual(engine.decode_value(payload, "UINT16", "ABCD"), 0x1009)


# ====================================================================== 마스터 ↔ 가상 슬레이브

def _model() -> ModbusSlaveModel:
    m = ModbusSlaveModel()
    m.set_bytes(1, 3, 100, struct.pack(">Hf", 1234, 3.5))
    m.set_bits(2, 1, 0, [1, 0, 1, 1, 0, 0, 0, 0, 1])
    m.units[9] = {}                 # 존재하지만 이미지 없음 → 예외 0x02
    return m


PLAN = [PollRequest(1, 3, 100, 3), PollRequest(2, 1, 0, 9), PollRequest(9, 3, 0, 1), PollRequest(5, 3, 0, 1)]


async def _run_master(master, cfg, seconds=0.5):
    got, errors = [], []

    async def on_response(slave, data, raw, protocol):
        got.append((slave, data, protocol))
        return True, "ok"

    hooks = DriverHooks(on_response=on_response, poll_plan=lambda: PLAN, on_error=errors.append)
    await master.start(cfg, hooks)
    await asyncio.sleep(seconds)
    status = master.as_dict()
    await master.stop()
    return got, errors, status


class TestMasters(unittest.TestCase):
    def _check(self, got, errors, status, protocol):
        by_slave = {s: d for s, d, _ in got}
        self.assertEqual(by_slave[1], struct.pack(">Hf", 1234, 3.5))
        self.assertEqual(by_slave[2], bytes([0b00001101, 0b00000001]))   # 코일은 LSB 먼저
        self.assertNotIn(9, by_slave)
        self.assertNotIn(5, by_slave)
        self.assertTrue(all(p == protocol for _, _, p in got))
        self.assertIn("modbus_exception", errors)
        self.assertIn("timeout", errors)
        errs = {e["slave"]: e["error"] for e in status["device_errors"]}
        self.assertIn("0x02", errs[9])
        self.assertIn("응답 없음", errs[5])
        self.assertGreaterEqual(status["polls_ok"], 2)
        self.assertEqual(status["protocol"], protocol)

    def test_tcp_master(self):
        async def scenario():
            model = _model()
            server = await model.serve_tcp()
            port = server.sockets[0].getsockname()[1]
            try:
                return await _run_master(ModbusTcpMaster(), {
                    "tcp_host": "127.0.0.1", "tcp_port": port,
                    "poll_interval_ms": 100, "response_timeout_ms": 100})
            finally:
                server.close()
                await server.wait_closed()

        self._check(*asyncio.run(scenario()), "modbus_tcp")

    def test_tcp_master_skips_late_response_from_previous_request(self):
        """이전 요청의 늦은 응답(다른 트랜잭션 ID)은 버리고 자기 응답을 기다린다."""
        model = _model()

        async def client(reader, writer):
            stale = modbus.pack_tcp(0xBEEF, 1, modbus.build_read_response_pdu(3, b"\xff" * 6))
            while True:
                try:
                    header = await reader.readexactly(7)
                except asyncio.IncompleteReadError:
                    break
                txn, _, length, unit = modbus.parse_mbap(header)
                pdu = await reader.readexactly(length - 1)
                resp = model.handle_pdu(unit, pdu)
                writer.write(stale + modbus.pack_tcp(txn, unit, resp))
                await writer.drain()
            writer.close()

        async def scenario():
            server = await asyncio.start_server(client, "127.0.0.1", 0)
            port = server.sockets[0].getsockname()[1]
            master = ModbusTcpMaster()
            got = []

            async def on_response(slave, data, raw, protocol):
                got.append(data)
                return True, "ok"

            await master.start({"tcp_host": "127.0.0.1", "tcp_port": port, "poll_interval_ms": 100,
                                "response_timeout_ms": 200},
                               DriverHooks(on_response=on_response, poll_plan=lambda: [PLAN[0]]))
            await asyncio.sleep(0.3)
            await master.stop()
            server.close()
            await server.wait_closed()
            return got

        got = asyncio.run(scenario())
        self.assertTrue(got)
        self.assertTrue(all(d == struct.pack(">Hf", 1234, 3.5) for d in got))

    def test_tcp_master_reports_connection_failure_and_keeps_retrying(self):
        async def scenario():
            sock = __import__("socket").socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()                                    # 아무도 듣지 않는 포트
            master = ModbusTcpMaster()
            await master.start({"tcp_host": "127.0.0.1", "tcp_port": port},
                               DriverHooks(poll_plan=lambda: PLAN))
            # Windows 는 닫힌 localhost 포트 연결 거부에 ~2초(SYN 재시도)가 걸린다
            for _ in range(80):
                await asyncio.sleep(0.1)
                if master.status == "error":
                    break
            status = master.as_dict()
            running = master._task is not None and not master._task.done()
            await master.stop()
            return status, running

        status, running = asyncio.run(scenario())
        self.assertEqual(status["status"], "error")
        self.assertIn("연결 실패", status["last_error"])
        self.assertTrue(running)

    def test_rtu_master_with_split_reads(self):
        master = ModbusRtuMaster()
        master._open_port = lambda: VirtualRtuPort(_model(), chunk=2)   # 2바이트씩 나눠 수신
        self._check(*asyncio.run(_run_master(master, {
            "port": "virtual", "baudrate": 115200, "poll_interval_ms": 100,
            "response_timeout_ms": 60})), "modbus_rtu")

    def test_rtu_master_rejects_corrupted_response(self):
        class NoisyPort(VirtualRtuPort):
            def write(self, data):
                n = super().write(data)
                if self._rx:
                    self._rx[3] ^= 0x40          # 데이터 1바이트 손상 → CRC 불일치
                return n

        master = ModbusRtuMaster()
        master._open_port = lambda: NoisyPort(_model())
        got, errors, status = asyncio.run(_run_master(master, {
            "port": "virtual", "baudrate": 115200, "poll_interval_ms": 100, "response_timeout_ms": 60}))
        self.assertEqual([s for s, _, _ in got], [])
        self.assertIn("bad_response", errors)
        self.assertIn("CRC", status["last_error"] + "".join(e["error"] for e in status["device_errors"]))

    def test_rtu_inter_frame_gap(self):
        m = ModbusRtuMaster()
        m.configure({"baudrate": 9600, "data_bits": 8, "parity": "E", "stop_bits": 1})
        self.assertAlmostEqual(m.inter_frame_gap_s, 3.5 * 11 / 9600)
        m.configure({"baudrate": 115200})
        self.assertAlmostEqual(m.inter_frame_gap_s, 0.00175)


# ====================================================================== 앱 통합

class TestAppIntegration(unittest.TestCase):
    """blank 프로파일에 기기를 직접 정의하고 Modbus 로 실수신한다."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        c = cls.client
        c.post("/api/serial/simulator", json={"enabled": False})
        c.post("/api/db/load-dataset", json={"name": "blank", "confirm": True})

        # 기기 A — 홀딩 레지스터 100~ (ABCD), 상태 워드 비트
        cls.dev_a = c.post("/api/devices", json={
            "slave_address": 1, "name": "Modbus PLC", "mb_function": 3, "mb_start": 100}).json()["id"]
        for body in (
            {"name": "압력", "byte_index": 0, "data_type": "UINT16", "scale": 0.1, "byte_order": "ABCD"},
            {"name": "온도", "byte_index": 2, "data_type": "INT16", "scale": 0.1, "byte_order": "ABCD"},
            {"name": "유량", "byte_index": 4, "data_type": "FLOAT32", "byte_order": "CDAB"},
            {"name": "운전", "byte_index": 8, "data_type": "UINT16", "byte_order": "ABCD", "bit_index": 9},
            {"name": "고장", "byte_index": 8, "data_type": "UINT16", "byte_order": "ABCD", "bit_index": 0},
        ):
            r = c.post("/api/datapoints", json={"device_id": cls.dev_a, **body})
            assert r.status_code == 200, r.text
        # 기기 B — 코일 (FC01) 0~
        cls.dev_b = c.post("/api/devices", json={
            "slave_address": 50, "name": "릴레이 모듈", "mb_function": 1, "mb_start": 0}).json()["id"]
        for name, bit in (("릴레이1", 0), ("릴레이4", 3)):
            c.post("/api/datapoints", json={"device_id": cls.dev_b, "name": name, "byte_index": 0,
                                            "data_type": "BIT", "bit_index": bit})
        # 기기 C — 등록돼 있지만 응답하지 않는 기기
        cls.dev_c = c.post("/api/devices", json={"slave_address": 77, "name": "무응답 기기"}).json()["id"]
        c.post("/api/datapoints", json={"device_id": cls.dev_c, "name": "x", "byte_index": 0})

        cls.model = ModbusSlaveModel()
        flow = struct.pack(">f", 42.5)
        cls.model.set_bytes(1, 3, 100, struct.pack(">Hh", 125, -55) + flow[2:] + flow[:2] + b"\x02\x00")
        cls.model.set_bits(50, 1, 0, [1, 1, 0, 0])
        cls.model.units[77] = {}
        cls.model.silent_units.add(77)

    @classmethod
    def tearDownClass(cls):
        c = cls.client
        c.put("/api/serial/config", json={"protocol": "fieldmon"})
        c.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        cls.client.__exit__(None, None, None)

    def _values(self, device_id, timeout=4.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            live = main_mod.STATE["latest"].get(device_id)
            if live and live["items"]:
                return {v["name"]: v["value"] for v in live["items"]}
            time.sleep(0.05)
        self.fail(f"기기 {device_id} 값이 들어오지 않았습니다")

    def _expect_values(self):
        a = self._values(self.dev_a)
        self.assertEqual(a["압력"], 12.5)
        self.assertEqual(a["온도"], -5.5)
        self.assertAlmostEqual(a["유량"], 42.5)
        self.assertEqual((a["운전"], a["고장"]), (1.0, 0.0))
        b = self._values(self.dev_b)
        self.assertEqual((b["릴레이1"], b["릴레이4"]), (1.0, 0.0))

    def test_auto_poll_count_is_exposed(self):
        devs = {d["id"]: d for d in self.client.get("/api/devices").json()["devices"]}
        self.assertIsNone(devs[self.dev_a]["mb_count"])
        self.assertEqual(devs[self.dev_a]["mb_count_auto"], 5)    # 10바이트 → 레지스터 5개
        self.assertEqual(devs[self.dev_b]["mb_count_auto"], 4)    # 비트 3 까지 → 코일 4개

    def test_modbus_tcp_end_to_end(self):
        c = self.client
        main_mod.STATE["latest"].clear()
        server = c.portal.call(self.model.serve_tcp, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            r = c.put("/api/serial/config", json={
                "protocol": "modbus_tcp", "tcp_host": "127.0.0.1", "tcp_port": port,
                "poll_interval_ms": 100, "response_timeout_ms": 100})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["protocol"], "modbus_tcp")
            self._expect_values()

            # 무응답 기기(77)는 응답 타임아웃이 지나야 실패로 집계된다
            deadline = time.time() + 3
            while True:
                status = c.get("/api/serial/status").json()
                if 77 in [e["slave"] for e in status["device_errors"]] or time.time() > deadline:
                    break
                time.sleep(0.05)
            self.assertEqual(status["protocol"], "modbus_tcp")
            self.assertEqual(status["status"], "connected")
            self.assertIn(77, [e["slave"] for e in status["device_errors"]])
            self.assertGreaterEqual(status["timeouts"], 1)
            packet = next(p for p in main_mod.STATE["packets"] if p["slave"] == 1)
            self.assertEqual(packet["protocol"], "modbus_tcp")
            self.assertTrue(packet["hex"].endswith("02 00"))       # 원시 ADU 가 콘솔/로그에 남는다
        finally:
            c.put("/api/serial/config", json={"protocol": "fieldmon"})

            async def close():
                server.close()
                await server.wait_closed()

            c.portal.call(close)

    def test_modbus_rtu_end_to_end(self):
        c = self.client
        main_mod.STATE["latest"].clear()
        with mock.patch.object(ModbusRtuMaster, "_open_port", lambda self: VirtualRtuPort(TestAppIntegration.model)):
            try:
                r = c.put("/api/serial/config", json={
                    "protocol": "modbus_rtu", "baudrate": 115200, "poll_interval_ms": 100,
                    "response_timeout_ms": 50})
                self.assertEqual(r.status_code, 200, r.text)
                self._expect_values()
                self.assertEqual(c.get("/api/serial/status").json()["protocol"], "modbus_rtu")
            finally:
                c.put("/api/serial/config", json={"protocol": "fieldmon"})

    def test_online_timeout_follows_slow_poll_interval(self):
        reader = main_mod.STATE["serial_reader"]
        with mock.patch.object(main_mod.STATE["serial_reader"], "enabled", True), \
                mock.patch.object(type(reader), "protocol", "modbus_tcp"), \
                mock.patch.object(reader, "poll_interval_s", 10.0, create=True):
            self.assertEqual(main_mod.online_timeout_s(), 30.0)
        self.assertEqual(main_mod.online_timeout_s(), main_mod.ONLINE_TIMEOUT_S)


# ====================================================================== API 검증

class TestProtocolApiValidation(unittest.TestCase):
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

    def status(self, resp, code):
        self.assertEqual(resp.status_code, code, resp.text)

    def test_serial_config_protocol_fields(self):
        c = self.client
        self.status(c.put("/api/serial/config", json={"protocol": "profibus"}), 400)
        self.status(c.put("/api/serial/config", json={"tcp_port": 70000}), 400)
        self.status(c.put("/api/serial/config", json={"tcp_host": "bad host"}), 400)
        self.status(c.put("/api/serial/config", json={"poll_interval_ms": 1}), 400)
        cfg = c.get("/api/serial/config").json()
        for key in ("protocol", "tcp_host", "tcp_port", "poll_interval_ms", "response_timeout_ms"):
            self.assertIn(key, cfg)

    def test_device_poll_settings(self):
        c = self.client
        dev = c.get("/api/devices").json()["devices"][0]
        url = f"/api/devices/{dev['id']}"
        self.status(c.put(url, json={"mb_function": 5}), 400)
        self.status(c.put(url, json={"mb_function": 3, "mb_count": 126}), 400)   # FC03 상한 125
        self.status(c.put(url, json={"mb_start": 65535, "mb_count": 2}), 400)
        self.status(c.put(url, json={"mb_function": 1, "mb_count": 2000}), 200)  # FC01 은 2000 까지
        self.status(c.put(url, json={"mb_function": 3, "mb_count": None}), 200)

    def test_point_byte_order_and_bit_index(self):
        c = self.client
        p = next(p for p in c.get("/api/datapoints").json()["data_points"] if p["data_type"] == "UINT16")
        self.assertEqual(p["byte_order"], "DCBA")        # 시드 데이터는 기존과 같은 리틀 엔디언
        url = f"/api/datapoints/{p['id']}"
        self.status(c.put(url, json={"byte_order": "XYZW"}), 400)
        self.status(c.put(url, json={"bit_index": 16}), 400)
        self.status(c.put(url, json={"byte_order": "big", "bit_index": 15}), 200)
        after = next(x for x in c.get("/api/datapoints").json()["data_points"] if x["id"] == p["id"])
        self.assertEqual((after["byte_order"], after["bit_index"]), ("ABCD", 15))
        # FLOAT32 로 바꾸면 bit_index 가 남아 있어 거절된다 — 먼저 해제해야 한다
        self.status(c.put(url, json={"data_type": "FLOAT32"}), 400)
        self.status(c.put(url, json={"data_type": "FLOAT32", "bit_index": None}), 200)


# ====================================================================== 마이그레이션 · 데이터셋

class TestMigrationAndDatasets(unittest.TestCase):
    def test_old_database_gets_protocol_columns_with_compatible_defaults(self):
        path = Path(tempfile.mkdtemp(prefix="fieldmon-migrate-")) / "old.db"
        con = sqlite3.connect(path)
        con.executescript("""
            CREATE TABLE serial_configs (id INTEGER PRIMARY KEY, port TEXT, baudrate INTEGER,
                data_bits INTEGER, parity TEXT, stop_bits INTEGER, frame_timeout_ms INTEGER,
                simulator INTEGER, updated_at TEXT);
            CREATE TABLE devices (id INTEGER PRIMARY KEY AUTOINCREMENT, slave_address INTEGER UNIQUE,
                name TEXT, description TEXT, pos_x REAL, pos_y REAL, pos_z REAL, mesh_id TEXT, created_at TEXT);
            CREATE TABLE data_points (id INTEGER PRIMARY KEY AUTOINCREMENT, device_id INTEGER, name TEXT,
                byte_index INTEGER, byte_length INTEGER, data_type TEXT, scale REAL, unit TEXT,
                alarm_min REAL, alarm_max REAL);
            INSERT INTO serial_configs VALUES (1, '/dev/ttyUSB0', 9600, 8, 'N', 1, 50, 0, '');
            INSERT INTO devices (slave_address, name) VALUES (1, 'old');
            INSERT INTO data_points (device_id, name, byte_index, byte_length, data_type, scale)
                VALUES (1, 'p', 0, 2, 'UINT16', 1.0);
        """)
        con.commit()
        con.close()

        async def migrate():
            import aiosqlite
            async with aiosqlite.connect(path) as db:
                added = await dbmod.migrate_protocol_columns(db)
                again = await dbmod.migrate_protocol_columns(db)
                row = await (await db.execute("SELECT byte_order, bit_index FROM data_points")).fetchone()
                cfg = await (await db.execute("SELECT protocol, tcp_port FROM serial_configs")).fetchone()
                devrow = await (await db.execute("SELECT mb_function, mb_start, mb_count FROM devices")).fetchone()
                return added, again, row, cfg, devrow

        added, again, row, cfg, devrow = asyncio.run(migrate())
        self.assertIn("data_points.byte_order", added)
        self.assertEqual(again, [])                         # 멱등
        self.assertEqual(row, ("DCBA", None))
        self.assertEqual(cfg, ("fieldmon", 502))
        self.assertEqual(devrow, (3, 0, None))

    def _raw(self, points):
        return {
            "id": "t", "name": "t", "devices": [dev(1, "d")], "points": points,
            "waves": [wave(1, p["name"], 1, 0, 10) for p in points],
        }

    def test_dataset_allows_bit_points_sharing_a_byte(self):
        build_dataset(self._raw([
            pt(1, "a", 0, "UINT16", byte_order="ABCD", bit_index=0),
            pt(1, "b", 0, "UINT16", byte_order="ABCD", bit_index=1),
        ]))

    def test_dataset_rejects_duplicate_bit(self):
        with self.assertRaisesRegex(ValueError, "비트"):
            build_dataset(self._raw([
                pt(1, "a", 0, "UINT16", bit_index=1),
                pt(1, "b", 0, "UINT16", bit_index=1),
            ]))


if __name__ == "__main__":
    unittest.main()
