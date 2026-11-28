"""RS-232/485 실기기로부터 실제 바이트를 읽어 프레임을 조립하는 리더.

시뮬레이터와 달리 이 경로는 물리 시리얼 포트(pyserial)를 폴링한다.
- 프레임 포맷: 7E | addr | func | len | payload[len] | CRC16(LE) | 7E
  ( engine.build_frame 과 동일 )
- CRC 검증, 미등록 slave 주소 필터링 등은 process_frame 이 그대로 처리한다
  (시뮬레이터와 완전히 같은 파서 경로를 탄다).
- 포트 열기 실패/읽기 오류 시 지수 백오프로 재연결을 시도하고, 실패 사유를
  status/last_error 로 노출한다. 프로세스는 죽지 않는다.

프레임 조립 (FrameAssembler)
----------------------------
이 포맷은 바이트 스터핑(escape)이 없으므로 **0x7E 가 데이터 안에도 나올 수 있다**
(값 126, slave 주소 126, CRC 바이트 등). 그래서 "다음 0x7E 까지" 를 프레임으로
자르면 그런 프레임은 전부 깨진다. 조립기는 대신

1. 0x7E 로 후보 시작점을 잡고
2. 헤더의 ``len`` 필드로 전체 길이(len + 7)를 계산해
3. 끝 바이트가 0x7E 이고 CRC 가 맞으면 프레임으로 확정한다.

검증에 실패하면 시작 바이트 1개만 버리고 재동기화하므로, 잘못 잡힌 시작점
(데이터 속 0x7E) 뒤에 있는 정상 프레임을 잃지 않는다.

``frame_timeout_ms`` 동안 새 바이트가 없는데 미완성 프레임이 버퍼에 남아 있으면
(전송 중 끊김, 노이즈) 버리고 재동기화한다.
"""

from __future__ import annotations

import asyncio
import contextlib
import struct
import time

try:
    import serial
    _HAVE_SERIAL = True
except Exception:  # pyserial 미설치 환경에서도 앱은 떠야 한다
    serial = None
    _HAVE_SERIAL = False

from .engine import crc16_modbus

STX = 0x7E
#: STX + addr + func + len + CRC(2) + STX — 페이로드를 뺀 고정 바이트 수
FRAME_OVERHEAD = 7
#: len 필드는 1바이트이므로 프레임 최대 길이는 255 + 7
MAX_FRAME = 255 + FRAME_OVERHEAD
#: frame_timeout_ms 설정이 없을 때 쓰는 기본값
DEFAULT_FRAME_TIMEOUT_S = 0.05


class FrameAssembler:
    """수신 바이트 스트림 → 완성 프레임. 길이 필드 기반 조립 + CRC 재동기화.

    ``feed()`` / ``expire()`` 는 ``(frame, crc_ok)`` 목록을 돌려준다.

    - ``crc_ok=True``  : 완성된 정상 프레임. 버퍼에서 소비된다.
    - ``crc_ok=False`` : 앞뒤 0x7E 는 맞지만 CRC 가 틀린 후보 (회선 노이즈로 깨진
      프레임일 가능성이 높다). 관측성(에러 로그·지표)을 위해 상위로 넘기되,
      버퍼에서는 시작 바이트 1개만 버린다 — 오탐이었다면 그 뒤의 정상 프레임을
      다시 찾을 수 있어야 하기 때문이다.
    """

    def __init__(self) -> None:
        self.buf = bytearray()
        #: 재동기화/타임아웃으로 버린 바이트 수 (노이즈 지표)
        self.dropped = 0
        self._last_rx: float | None = None

    def feed(self, chunk: bytes, now: float | None = None) -> list[tuple[bytes, bool]]:
        if chunk:
            self.buf += chunk
            self._last_rx = time.monotonic() if now is None else now
        return self._drain()

    def expire(self, now: float, timeout_s: float) -> list[tuple[bytes, bool]]:
        """마지막 수신 후 ``timeout_s`` 가 지났는데 미완성 데이터가 남아 있으면 버린다.

        시작 바이트를 하나씩 버리며 다시 조립해 보므로, 잘못 잡힌 시작점 뒤에
        이미 도착해 있던 정상 프레임은 이 과정에서 회수된다.
        """
        out: list[tuple[bytes, bool]] = []
        if (not self.buf or timeout_s <= 0 or self._last_rx is None
                or now - self._last_rx < timeout_s):
            return out
        while self.buf:
            self.dropped += 1
            del self.buf[:1]
            out.extend(self._drain())
        return out

    def _drain(self) -> list[tuple[bytes, bool]]:
        out: list[tuple[bytes, bool]] = []
        buf = self.buf
        while buf:
            start = buf.find(STX)
            if start < 0:
                # 0x7E 가 하나도 없으면 전부 노이즈
                self.dropped += len(buf)
                buf.clear()
                break
            if start:
                self.dropped += start
                del buf[:start]
            if len(buf) < 4:
                break                       # 헤더(STX addr func len)가 아직 덜 왔다
            total = buf[3] + FRAME_OVERHEAD
            if len(buf) < total:
                break                       # 본문이 아직 덜 왔다 → 다음 수신을 기다린다
            if buf[total - 1] == STX:
                if _crc_ok(buf, 0, total):
                    out.append((bytes(buf[:total]), True))
                    del buf[:total]
                    continue
                # 후보 구간 안에서 정상 프레임이 시작되면 이 후보는 잘못 잡힌
                # 시작점이다 (예: 깨진 프레임의 끝 0x7E + 다음 프레임 헤더).
                # 그런 경우까지 CRC 오류로 보고하면 오류 1건이 여러 번 집계된다.
                if not self._overlaps_valid_frame(total):
                    out.append((bytes(buf[:total]), False))
            # 잘못 잡힌 시작점 — 시작 바이트만 버리고 재동기화
            self.dropped += 1
            del buf[:1]
        return out

    def _overlaps_valid_frame(self, end: int) -> bool:
        buf = self.buf
        i = buf.find(STX, 1, end)
        while i != -1:
            if len(buf) - i >= 4:
                total = buf[i + 3] + FRAME_OVERHEAD
                if (len(buf) - i >= total and buf[i + total - 1] == STX
                        and _crc_ok(buf, i, total)):
                    return True
            i = buf.find(STX, i + 1, end)
        return False


def _crc_ok(buf: bytearray, start: int, total: int) -> bool:
    """buf[start:start+total] 프레임의 CRC 가 맞는가 (addr|func|len|payload 대상)."""
    body = bytes(buf[start + 1:start + total - 3])
    return crc16_modbus(body) == struct.unpack_from("<H", buf, start + total - 3)[0]


def extract_frames(buf: bytearray) -> tuple[list[bytes], bytearray]:
    """(하위 호환) 버퍼에서 CRC 가 맞는 완성 프레임만 뽑아낸다.

    불완전한 꼬리는 ``buf`` 에 남겨 다음 호출에서 이어 붙일 수 있게 한다.
    """
    asm = FrameAssembler()
    asm.buf = buf
    frames = [f for f, ok in asm._drain() if ok]
    return frames, asm.buf


class SerialReader:
    """``fieldmon`` 프로토콜 드라이버 — 버스를 수동으로 듣는다 (폴링하지 않음)."""

    protocol = "fieldmon"

    def __init__(self):
        self.enabled = False
        self.port: str | None = None
        self.baudrate: int | None = None
        self.status = "stopped"          # stopped | connecting | connected | error
        self.last_error: str | None = None
        self.last_rx: float | None = None
        self.frames_rx = 0
        self.frames_bad = 0
        self.bytes_rx = 0
        self.bytes_dropped = 0
        self.frame_timeout_s = DEFAULT_FRAME_TIMEOUT_S
        self._task: asyncio.Task | None = None

    def as_dict(self) -> dict:
        return {
            "protocol": self.protocol,
            "available": _HAVE_SERIAL,
            "enabled": self.enabled,
            "port": self.port,
            "baudrate": self.baudrate,
            "status": self.status,
            "last_error": self.last_error,
            "last_rx": self.last_rx,
            "frames_rx": self.frames_rx,
            "frames_bad": self.frames_bad,
            "bytes_rx": self.bytes_rx,
            "bytes_dropped": self.bytes_dropped,
            "frame_timeout_ms": round(self.frame_timeout_s * 1000),
        }

    async def start(self, cfg: dict, on_frame):
        """cfg: serial_configs 행 dict. 이미 떠 있으면 재시작한다.

        ``on_frame`` 은 콜러블 또는 ``DriverHooks`` (``hooks.on_frame`` 사용).
        """
        on_frame = getattr(on_frame, "on_frame", on_frame)
        await self.stop()
        self.enabled = True
        self.port = cfg["port"]
        self.baudrate = int(cfg.get("baudrate") or 9600)
        self.status = "connecting"
        self._bytesize = int(cfg.get("data_bits") or 8)
        self._parity = (cfg.get("parity") or "N").upper()
        self._stopbits = float(cfg.get("stop_bits") or 1)
        timeout_ms = cfg.get("frame_timeout_ms")
        self.frame_timeout_s = (
            max(1, int(timeout_ms)) / 1000.0 if timeout_ms is not None else DEFAULT_FRAME_TIMEOUT_S
        )
        self._task = asyncio.create_task(self._run(on_frame))

    async def stop(self):
        self.enabled = False
        task, self._task = self._task, None
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if self.status != "stopped":
            self.status = "stopped"

    async def _run(self, on_frame):
        backoff = 1.0
        while self.enabled:
            try:
                ser = self._open_port()
            except Exception as exc:
                self.status = "error"
                self.last_error = f"{type(exc).__name__}: {exc}"
                print(f"[serial] 포트 열기 실패 ({self.port}): {self.last_error} — {backoff:.1f}s 후 재시도", flush=True)
                await asyncio.sleep(min(backoff, 5.0))
                backoff = min(backoff * 1.7, 5.0)
                continue
            backoff = 1.0
            self.status = "connected"
            self.last_error = None
            print(f"[serial] 포트 열림: {self.port} @ {self.baudrate}", flush=True)
            asm = FrameAssembler()
            try:
                while self.enabled:
                    try:
                        chunk = ser.read(512)  # timeout=0 → 즉시 반환 (논블로킹)
                    except Exception as exc:
                        raise RuntimeError(f"읽기 오류: {exc}") from exc
                    now = time.monotonic()
                    if chunk:
                        self.bytes_rx += len(chunk)
                        items = asm.feed(chunk, now)
                    else:
                        items = asm.expire(now, self.frame_timeout_s)
                    self.bytes_dropped += asm.dropped
                    asm.dropped = 0
                    for frame, _crc_ok in items:
                        self.frames_rx += 1
                        self.last_rx = time.time()
                        try:
                            # CRC 불일치 후보도 넘긴다 — process_frame 이 에러 로그·지표를 남긴다
                            ok, reason = await on_frame(frame)
                        except Exception as exc:  # 파서/DB 오류가 리더를 죽이면 안 됨
                            ok, reason = False, f"{type(exc).__name__}: {exc}"
                        if not ok:
                            self.frames_bad += 1
                            print(f"[serial] 프레임 처리 실패: {reason}", flush=True)
                    if not chunk:
                        await asyncio.sleep(0.01)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.status = "error"
                self.last_error = str(exc)
                print(f"[serial] {self.last_error} — 재연결 시도", flush=True)
                await asyncio.sleep(1.0)
            finally:
                try:
                    ser.close()
                except Exception:
                    pass
        self.status = "stopped"

    def _open_port(self):
        if not _HAVE_SERIAL or serial is None:
            raise RuntimeError("pyserial이 설치되지 않았습니다")
        assert self.baudrate is not None
        parity = {"N": serial.PARITY_NONE, "E": serial.PARITY_EVEN, "O": serial.PARITY_ODD}.get(self._parity, serial.PARITY_NONE)
        ser = serial.Serial()
        ser.port = self.port
        ser.baudrate = self.baudrate
        ser.bytesize = serial.EIGHTBITS if self._bytesize == 8 else serial.SEVENBITS
        ser.parity = parity
        ser.stopbits = serial.STOPBITS_TWO if self._stopbits == 2 else serial.STOPBITS_ONE
        ser.timeout = 0  # 논블로킹
        ser.write_timeout = 1
        ser.open()
        return ser
