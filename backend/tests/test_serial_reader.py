"""실기기 수신 경로의 프레임 조립기(FrameAssembler) 테스트.

이 프레임 포맷에는 바이트 스터핑이 없어서 0x7E 가 데이터 안에도 나온다
(값 126, slave 주소 126, CRC 바이트 등). "다음 0x7E 까지" 를 한 프레임으로 자르던
옛 구현은 그런 프레임을 모두 잃었다 — 여기서는 그 회귀를 막는다.

실행: cd backend && python -m unittest tests.test_serial_reader -v
"""

import asyncio
import random
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import engine  # noqa: E402
from app.serial_reader import FrameAssembler, SerialReader, extract_frames  # noqa: E402


def ok_frames(items):
    return [f for f, ok in items if ok]


class TestFrameAssembler(unittest.TestCase):
    def test_stx_byte_inside_payload(self):
        """값 126(0x7E)이 페이로드에 있어도 프레임이 온전히 조립된다."""
        frame = engine.build_frame(1, struct.pack("<HH", 126, 300))
        self.assertIn(0x7E, frame[1:-1])
        self.assertEqual(ok_frames(FrameAssembler().feed(frame)), [frame])

    def test_slave_address_126(self):
        frame = engine.build_frame(126, b"\x01\x02")
        self.assertEqual(ok_frames(FrameAssembler().feed(frame)), [frame])

    def test_payload_length_126(self):
        frame = engine.build_frame(3, bytes(range(126)))
        self.assertEqual(ok_frames(FrameAssembler().feed(frame)), [frame])

    def test_frame_split_across_reads(self):
        frame = engine.build_frame(5, b"\x7e\x7e\x00\x10")
        asm = FrameAssembler()
        got = []
        for b in frame:
            got += ok_frames(asm.feed(bytes([b])))
        self.assertEqual(got, [frame])
        self.assertEqual(asm.buf, bytearray())

    def test_back_to_back_frames(self):
        frames = [engine.build_frame(s, struct.pack("<H", 0x7E7E)) for s in (1, 2, 126)]
        self.assertEqual(ok_frames(FrameAssembler().feed(b"".join(frames))), frames)

    def test_leading_noise_is_dropped_and_counted(self):
        frame = engine.build_frame(2, b"\x00\x01")
        asm = FrameAssembler()
        self.assertEqual(ok_frames(asm.feed(b"\x00\xff\x13" + frame)), [frame])
        self.assertEqual(asm.dropped, 3)

    def test_false_start_does_not_swallow_following_frame(self):
        """노이즈 속 0x7E 가 큰 길이를 주장해도 뒤따르는 정상 프레임을 잃지 않는다.

        잘못된 시작점이 요구하는 길이만큼 바이트가 쌓이면 CRC 검증에 실패하고,
        시작 바이트 1개만 버린 뒤 재동기화해 정상 프레임을 회수한다.
        """
        frame = engine.build_frame(4, b"\x10\x20\x30")
        noise = bytes([0x7E, 0x09, 0x03, 40])          # len=40 을 주장하는 가짜 헤더
        asm = FrameAssembler()
        got = ok_frames(asm.feed(noise + frame))
        got += ok_frames(asm.feed(engine.build_frame(4, bytes(40))))
        self.assertIn(frame, got)

    def test_crc_error_is_reported_and_next_frame_recovered(self):
        good = engine.build_frame(1, b"\x01\x02")
        bad = bytearray(engine.build_frame(1, b"\x05\x06"))
        bad[4] ^= 0xFF                                   # 페이로드 손상 → CRC 불일치
        items = FrameAssembler().feed(bytes(bad) + good)
        # 관측성용으로 상위에 보고하되, 정확히 1건만 (깨진 프레임의 끝 0x7E 와
        # 다음 프레임 헤더가 만드는 가짜 후보는 오류로 중복 집계하지 않는다)
        self.assertEqual([f for f, ok in items if not ok], [bytes(bad)])
        self.assertEqual(ok_frames(items), [good])

    def test_expire_discards_stalled_partial_frame(self):
        """frame_timeout 동안 끝이 안 오면 미완성 프레임을 버리고 재동기화한다."""
        frame = engine.build_frame(7, b"\x01\x02\x03")
        asm = FrameAssembler()
        self.assertEqual(asm.feed(frame[:5], now=0.0), [])
        self.assertEqual(asm.expire(now=0.01, timeout_s=0.05), [])   # 아직 타임아웃 전
        self.assertEqual(asm.expire(now=1.0, timeout_s=0.05), [])
        self.assertEqual(asm.buf, bytearray())
        self.assertEqual(ok_frames(asm.feed(frame, now=1.1)), [frame])

    def test_expire_recovers_frame_behind_false_start(self):
        """가짜 시작점 뒤에 이미 도착한 정상 프레임은 타임아웃 처리 중 회수된다."""
        frame = engine.build_frame(8, b"\xAA")
        asm = FrameAssembler()
        self.assertEqual(asm.feed(bytes([0x7E, 1, 3, 200]) + frame, now=0.0), [])
        self.assertEqual(ok_frames(asm.expire(now=1.0, timeout_s=0.05)), [frame])

    def test_noisy_random_stream_recovers_every_frame(self):
        rng = random.Random(1234)
        sent, stream = [], bytearray()
        for _ in range(1500):
            if rng.random() < 0.05:                      # 회선 노이즈 삽입
                stream += bytes(rng.randrange(256) for _ in range(rng.randint(1, 12)))
            frame = engine.build_frame(
                rng.randint(1, 247), bytes(rng.randrange(256) for _ in range(rng.randint(0, 40))))
            sent.append(frame)
            stream += frame
        asm, got, i = FrameAssembler(), [], 0
        while i < len(stream):                           # 임의 크기 청크로 수신
            n = rng.randint(1, 64)
            got += ok_frames(asm.feed(bytes(stream[i:i + n]), now=0.0))
            i += n
        got += ok_frames(asm.expire(now=1.0, timeout_s=0.05))
        self.assertEqual(got, sent)

    def test_legacy_extract_frames_api(self):
        frame = engine.build_frame(9, b"\x7e\x00")
        frames, rest = extract_frames(bytearray(frame + frame[:3]))
        self.assertEqual(frames, [frame])
        self.assertEqual(bytes(rest), frame[:3])


class _FakePort:
    """pyserial Serial 대역 — 정해진 청크를 순서대로 돌려주고 이후엔 빈 바이트."""

    def __init__(self, chunks):
        self.chunks = list(chunks)

    def read(self, _n):
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        pass


class TestSerialReaderLoop(unittest.TestCase):
    def test_reader_dispatches_frames_and_counts(self):
        good1 = engine.build_frame(1, struct.pack("<H", 126))      # 0x7E 포함
        good2 = engine.build_frame(126, b"\x01")
        bad = bytearray(engine.build_frame(2, b"\x05\x06"))
        bad[4] ^= 0xFF
        stalled = engine.build_frame(3, b"\x01\x02")[:5]          # 끝이 오지 않는 프레임
        chunks = [b"\x00\x00" + good1[:4], good1[4:] + bytes(bad), good2, stalled]
        # 버려지는 바이트: 앞쪽 노이즈 2 + CRC 가 깨진 프레임 전체 + 타임아웃된 미완성 프레임
        expected_dropped = 2 + len(bad) + len(stalled)

        async def scenario():
            reader = SerialReader()
            reader._open_port = lambda: _FakePort(chunks)
            seen = []

            async def on_frame(frame):
                ok = engine.parse_frame(frame) is not None
                seen.append((frame, ok))
                return ok, "ok" if ok else "crc"

            await reader.start({"port": "fake", "baudrate": 9600, "frame_timeout_ms": 20}, on_frame)
            for _ in range(200):                       # 최대 2초 — 타임아웃 처리까지 대기
                await asyncio.sleep(0.01)
                if not reader._task or reader.bytes_dropped >= expected_dropped:
                    break
            status = reader.as_dict()
            await reader.stop()
            return seen, status

        seen, status = asyncio.run(scenario())
        self.assertEqual([f for f, ok in seen if ok], [good1, good2])
        self.assertEqual(status["frames_rx"], 3)
        self.assertEqual(status["frames_bad"], 1)
        self.assertEqual(status["frame_timeout_ms"], 20)
        self.assertEqual(status["bytes_dropped"], expected_dropped)


if __name__ == "__main__":
    unittest.main()
