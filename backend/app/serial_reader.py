"""RS-232/485 실기기로부터 실제 바이트를 읽어 프레임을 조립하는 리더.

시뮬레이터와 달리 이 경로는 물리 시리얼 포트(pyserial)를 폴링한다.
- 프레임 구분: 0x7E ... 0x7E ( engine.build_frame 과 동일 포맷 )
- CRC 검증, 미등록 slave 주소 필터링 등은 process_frame 이 그대로 처리한다
  (시뮬레이터와 완전히 같은 파서 경로를 탄다).
- 포트 열기 실패/읽기 오류 시 지수 백오프로 재연결을 시도하고, 실패 사유를
  status/last_error 로 노출한다. 프로세스는 죽지 않는다.
"""

from __future__ import annotations

import asyncio
import contextlib
import time

try:
    import serial
    _HAVE_SERIAL = True
except Exception:  # pyserial 미설치 환경에서도 앱은 떠야 한다
    serial = None
    _HAVE_SERIAL = False

STX = 0x7E
MAX_FRAME = 256


def extract_frames(buf: bytearray) -> tuple[list[bytes], bytearray]:
    """버퍼에서 완성된 프레임들을 뽑아낸다. 불완전한 꼬리는 다음 호출을 위해 유지한다."""
    frames: list[bytes] = []
    i = 0
    while True:
        start = buf.find(STX, i)
        if start == -1:
            # 0x7E가 하나도 없으면 버퍼를 비운다 (노이즈 방류)
            buf.clear()
            break
        end = buf.find(STX, start + 1)
        if end == -1:
            # 시작 프레임만 있고 끝이 아직 안 온 상태 → 프레임 시작 위치만 남긴다
            del buf[:start]
            break
        frame = bytes(buf[start:end + 1])
        if 7 <= len(frame) <= MAX_FRAME:
            frames.append(frame)
            del buf[:end + 1]
            i = 0
        else:
            # 길이가 말이 안 되는 프레임 → 시작 바이트만 버리고 재탐색
            del buf[:start + 1]
            i = 0
    return frames, buf


class SerialReader:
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
        self._task: asyncio.Task | None = None

    def as_dict(self) -> dict:
        return {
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
        }

    async def start(self, cfg: dict, on_frame):
        """cfg: serial_configs 행 dict. 이미 떠 있으면 재시작한다."""
        await self.stop()
        self.enabled = True
        self.port = cfg["port"]
        self.baudrate = int(cfg.get("baudrate") or 9600)
        self.status = "connecting"
        self._bytesize = int(cfg.get("data_bits") or 8)
        self._parity = (cfg.get("parity") or "N").upper()
        self._stopbits = float(cfg.get("stop_bits") or 1)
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
            buf = bytearray()
            try:
                while self.enabled:
                    try:
                        chunk = ser.read(512)  # timeout=0 → 즉시 반환 (논블로킹)
                    except Exception as exc:
                        raise RuntimeError(f"읽기 오류: {exc}") from exc
                    if chunk:
                        self.bytes_rx += len(chunk)
                        buf += chunk
                        frames, buf = extract_frames(buf)
                        for frame in frames:
                            self.frames_rx += 1
                            self.last_rx = time.time()
                            try:
                                ok, reason = await on_frame(frame)
                            except Exception as exc:  # 파서/DB 오류가 리더를 죽이면 안 됨
                                ok, reason = False, f"{type(exc).__name__}: {exc}"
                            if not ok:
                                self.frames_bad += 1
                                print(f"[serial] 프레임 처리 실패: {reason}", flush=True)
                    else:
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
