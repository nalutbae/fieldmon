"""FieldMon 엔진 회귀 테스트 — 프레임 파싱/인코딩 (표준 라이브러리 unittest).

실행: cd backend && . .venv/bin/activate && python -m unittest discover -s tests -v
"""

import struct
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import engine  # noqa: E402


class TestFrameCodec(unittest.TestCase):
    """프레임 포맷: 7E | addr | 0x03 | len | data | CRC16-LE | 7E"""

    def test_round_trip(self):
        payload = bytes([0x00, 0x64])
        frame = engine.build_frame(1, payload)
        self.assertEqual(frame[0], engine.FRAME_STX)
        self.assertEqual(frame[-1], engine.FRAME_STX)
        addr, parsed = engine.parse_frame(frame)
        self.assertIsNotNone(addr)
        self.assertEqual(addr, 1)
        self.assertEqual(parsed, payload)

    def test_crc_mismatch_returns_none(self):
        frame = bytearray(engine.build_frame(1, bytes([0x00, 0x64])))
        frame[-2] ^= 0xFF  # CRC 깨뜨리기
        self.assertIsNone(engine.parse_frame(bytes(frame)))

    def test_length_mismatch_returns_none_instead_of_raising(self):
        """길이 필드가 실제 바이트열과 어긋나면 예외가 아니라 None.

        회귀 테스트: 예외가 올라오면 수신 경로 전체가 죽는다.
        """
        body = bytes([0x01, 0x03, 0x20]) + bytes(4)  # 길이 필드=32인데 실제는 4바이트
        frame = bytes([engine.FRAME_STX]) + body + bytes([engine.FRAME_STX])
        self.assertIsNone(engine.parse_frame(frame))

    def test_truncated_and_garbage_frames_return_none(self):
        for raw in (b"", b"\x7e\x01", b"\x00" * 16, bytes([engine.FRAME_STX]) * 5):
            self.assertIsNone(engine.parse_frame(raw))

    def test_crc16_known_vector(self):
        # Modbus CRC16: "123456789" → 0x4B37
        self.assertEqual(engine.crc16_modbus(b"123456789"), 0x4B37)


class TestValueCodec(unittest.TestCase):
    """데이터 타입 인코딩/디코딩."""

    def test_uint8_round_trip(self):
        """회귀 테스트: UINT8 미지원으로 시뮬레이터가 2번째 패킷부터 죽던 버그."""
        raw = engine.encode_value(2.4, "UINT8", 0.1)   # 2.4 / 0.1 → 24 (1바이트)
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0], 24)
        self.assertAlmostEqual(engine.decode_value(raw, "UINT8") * 0.1, 2.4)

    def test_int8_round_trip(self):
        raw = engine.encode_value(-12.0, "INT8", 1.0)
        self.assertAlmostEqual(engine.decode_value(raw, "INT8"), -12.0)

    def test_all_supported_types_round_trip(self):
        cases = [
            ("INT8", -42.0, 1.0), ("UINT8", 200.0, 1.0), ("BIT", 1.0, 1.0),
            ("INT16", -3000.0, 1.0), ("UINT16", 65000.0, 1.0),
            ("INT32", -70000.0, 1.0), ("UINT32", 4000000000.0, 1.0),
            ("FLOAT32", 1234.5, 1.0),
        ]
        for dtype, value, scale in cases:
            with self.subTest(dtype=dtype):
                raw = engine.encode_value(value, dtype, scale)
                self.assertEqual(len(raw), engine.type_byte_length(dtype))
                self.assertAlmostEqual(engine.decode_value(raw, dtype), value, places=2)

    def test_scale_is_applied_on_both_sides(self):
        raw = engine.encode_value(12.0, "UINT16", 0.1)
        self.assertEqual(struct.unpack("<H", raw)[0], 120)
        self.assertAlmostEqual(engine.decode_value(raw, "UINT16") * 0.1, 12.0)

    def test_unknown_type_raises_value_error(self):
        with self.assertRaises(ValueError):
            engine.encode_value(1.0, "WAT", 1.0)
        with self.assertRaises(ValueError):
            engine.decode_value(b"\x01\x02", "WAT")
        with self.assertRaises(ValueError):
            engine.type_byte_length("WAT")

    def test_short_buffer_raises_value_error_not_struct_error(self):
        with self.assertRaises(ValueError):
            engine.decode_value(b"\x01", "UINT16")

    def test_encode_clamps_out_of_range(self):
        self.assertEqual(engine.encode_value(9999, "UINT8", 1.0), bytes([255]))
        self.assertEqual(engine.encode_value(-9999, "UINT8", 1.0), bytes([0]))


class TestCompare(unittest.TestCase):
    def test_operators(self):
        self.assertTrue(engine.compare(">", 10, 5))
        self.assertFalse(engine.compare(">", 5, 10))
        self.assertTrue(engine.compare(">=", 5, 5))
        self.assertTrue(engine.compare("<=", 5, 5))
        self.assertTrue(engine.compare("==", 5, 5))
        self.assertTrue(engine.compare("!=", 4, 5))
        self.assertFalse(engine.compare("??", 4, 5))  # 미지원 연산자는 False


class TestHysteresis(unittest.TestCase):
    """관계 활성 판정 히스테리시스 — 임계값 근처 깜빡임 방지."""

    def test_not_active_uses_plain_threshold(self):
        """아직 꺼져 있던 관계는 활성 임계값을 넘어야 켜진다."""
        self.assertTrue(engine.compare_hysteresis(">", 76.0, 75.0, False))
        self.assertFalse(engine.compare_hysteresis(">", 74.0, 75.0, False))

    def test_active_relation_stays_on_inside_margin(self):
        """켜져 있던 관계는 해제 임계값(= 임계값 - 마진)까지 물러나야 꺼진다.

        회귀 테스트: 마진 없이 비교하면 74.0 에서 즉시 꺼져 링크가 깜빡인다.
        """
        margin = engine.relation_margin(75.0)
        self.assertTrue(engine.compare_hysteresis(">", 75.0 - margin + 0.01, 75.0, True))
        self.assertFalse(engine.compare_hysteresis(">", 75.0 - margin - 0.01, 75.0, True))

    def test_margin_scales_with_threshold(self):
        """큰 임계값일수록 마진이 크고, 아주 작은 임계값은 최소값으로 보호된다."""
        self.assertGreater(engine.relation_margin(1000.0), engine.relation_margin(10.0))
        self.assertEqual(engine.relation_margin(0.0), engine.RELATION_MARGIN_MIN)
        self.assertEqual(engine.relation_margin(1.0), engine.RELATION_MARGIN_MIN)

    def test_all_operators_support_hysteresis(self):
        """각 연산자에 대해 켜짐/해제 판정이 마진 안에서 유지되는지 확인.

        threshold=5.0, margin=0.5 기준:
          - ">"  → 해제 임계값 4.5  (4.6 은 유지, 4.0 은 해제)
          - "<"  → 해제 임계값 5.5  (5.3 은 유지, 6.0 은 해제)
        """
        threshold = 5.0
        margin = engine.relation_margin(threshold)
        self.assertEqual(margin, 0.5)

        cases = [
            # op, 켜짐 판정용 값, 마진 안쪽(유지), 확실히 벗어나는 값(해제)
            (">", 10.0, threshold - margin / 2, threshold - margin - 0.5),
            (">=", 10.0, threshold - margin / 2, threshold - margin - 0.5),
            ("<", 1.0, threshold + margin / 2, threshold + margin + 0.5),
            ("<=", 1.0, threshold + margin / 2, threshold + margin + 0.5),
        ]
        for op, above, inside, outside in cases:
            with self.subTest(op=op):
                # 아직 꺼져 있던 관계는 활성 임계값으로 켜진다
                self.assertTrue(engine.compare_hysteresis(op, above, threshold, False))
                # 켜져 있던 관계는 마진 안쪽에서 계속 켜짐 (깜빡임 방지)
                self.assertTrue(engine.compare_hysteresis(op, inside, threshold, True))
                # 확실히 반대편으로 벗어나야 꺼짐
                self.assertFalse(engine.compare_hysteresis(op, outside, threshold, True))

    def test_equality_uses_band(self):
        """'==' 는 임계값 근처(마진 이내)에 있으면 켜짐 상태를 유지한다."""
        self.assertTrue(engine.compare_hysteresis("==", 5.0, 5.0, True))
        self.assertTrue(engine.compare_hysteresis("==", 5.2, 5.0, True))
        self.assertFalse(engine.compare_hysteresis("==", 9.0, 5.0, True))

    def test_not_equal_needs_no_margin(self):
        self.assertTrue(engine.compare_hysteresis("!=", 4.0, 5.0, True))
        self.assertTrue(engine.compare_hysteresis("!=", 4.0, 5.0, False))
        self.assertFalse(engine.compare_hysteresis("!=", 5.0, 5.0, False))


class TestSimulatorScale(unittest.TestCase):
    """시뮬레이터 파형 스케일 — FLOAT32 + scale=0.001 포인트 단위 오류 방지.

    회귀 테스트: 파형이 표시 단위(kW) 아닌 raw 단위로 적혀 있으면
    발전기 수전력이 42만 kW 로 표시되고 항상 경보 상태가 된다.
    """

    def test_float32_scaled_points_use_display_units(self):
        """scale=0.001 인 FLOAT32 포인트의 파형 값은 표시 단위여야 한다."""
        for slave, point, unit_max in ((7, "수전력", 900.0), (10, "유효 전력", 350.0)):
            with self.subTest(point=point):
                wave = engine.WAVE_TABLE[(slave, point)]
                self.assertLess(wave.base, unit_max,
                                f"{point}: 파형 base가 경보 상한({unit_max})을 넘으면 상시 경보가 된다")
                # raw 로 인코딩 → 디코딩해도 표시 단위 값이 유지되어야 한다
                raw = engine.encode_value(wave.base, "FLOAT32", 0.001)
                self.assertAlmostEqual(engine.decode_value(raw, "FLOAT32") * 0.001, wave.base, places=2)

    def test_all_wave_bases_fit_their_alarm_bounds(self):
        """모든 파형 base/최대가 해당 포인트의 경보 상한 안에 있어야 한다."""
        bounds = {
            (7, "수전력"): 900.0,
            (10, "유효 전력"): 350.0,
        }
        for key, unit_max in bounds.items():
            wave = engine.WAVE_TABLE[key]
            with self.subTest(point=key[1]):
                self.assertLessEqual(wave.base + wave.amp, unit_max)

    def test_spike_scenarios_exist_for_seed_relations(self):
        """시드 관계 #3/#4 의 임계값을 넘도록 스파이크 시나리오가 정의돼 있어야 한다."""
        spikes = {(s, name): (period, duration, forced, swing)
                  for s, name, period, duration, forced, swing in engine._SPIKE_SCENARIOS}
        self.assertIn((5, "드럼 온도"), spikes)   # 관계 #3: 드럼 온도 > 175
        self.assertIn((10, "메인 전류"), spikes)   # 관계 #4: 메인 전류 > 420
        for key, (period, duration, forced, swing) in spikes.items():
            with self.subTest(point=key[1]):
                self.assertGreater(forced - swing, 0)
                self.assertLess(duration, period, "지속 시간이 주기보다 길면 스파이크가 영원히 이어진다")


if __name__ == "__main__":
    unittest.main()
