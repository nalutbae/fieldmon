"""Modbus 폴링 마스터 — RTU(시리얼) / TCP.

공통 동작 (PollingMaster)
-------------------------
1. 연결 (실패 시 1 → 1.7 → … → 5초 지수 백오프로 재시도, 프로세스는 죽지 않는다)
2. 매 주기마다 ``hooks.poll_plan()`` 의 요청을 차례로 보내고 응답을 검증한다
3. 검증된 데이터 영역을 ``hooks.on_response()`` 로 넘긴다
4. ``poll_interval_ms`` 에서 이번 주기 소요 시간을 뺀 만큼 쉰다

기기 1대의 무응답·예외 응답은 그 기기만 실패로 집계하고 다음 기기로 넘어간다.
연결 자체가 끊기면(포트 오류, TCP 끊김) 재연결한다.
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import time

from . import modbus
from .base import DriverHooks, PollRequest

try:
    import serial
    _HAVE_SERIAL = True
except Exception:  # pyserial 미설치 환경에서도 앱은 떠야 한다
    serial = None
    _HAVE_SERIAL = False

DEFAULT_POLL_INTERVAL_S = 1.0
DEFAULT_RESPONSE_TIMEOUT_S = 0.5
CONNECT_TIMEOUT_S = 3.0


class ConnectionLost(Exception):
    """전송 계층 오류 — 재연결이 필요하다."""


class ResponseTimeout(Exception):
    """응답 타임아웃 — 해당 기기만 실패 처리한다."""


class PollingMaster:
    protocol = "?"

    def __init__(self) -> None:
        self.enabled = False
        self.status = "stopped"
        self.last_error: str | None = None
        self.last_rx: float | None = None
        self.polls_ok = 0
        self.polls_failed = 0
        self.timeouts = 0
        self.exceptions = 0
        self.bytes_rx = 0
        self.bytes_tx = 0
        self.cycle_ms: float | None = None
        self.poll_interval_s = DEFAULT_POLL_INTERVAL_S
        self.response_timeout_s = DEFAULT_RESPONSE_TIMEOUT_S
        #: slave → 마지막 실패 사유 (성공하면 지운다)
        self.device_errors: dict[int, str] = {}
        self._task: asyncio.Task | None = None

    # ---------------------------------------------------------- 수명주기

    def configure(self, cfg: dict) -> None:
        interval = cfg.get("poll_interval_ms")
        timeout = cfg.get("response_timeout_ms")
        self.poll_interval_s = (max(10, int(interval)) / 1000.0) if interval is not None else DEFAULT_POLL_INTERVAL_S
        self.response_timeout_s = (max(10, int(timeout)) / 1000.0) if timeout is not None else DEFAULT_RESPONSE_TIMEOUT_S

    async def start(self, cfg: dict, hooks: DriverHooks) -> None:
        await self.stop()
        self.configure(cfg)
        self.enabled = True
        self.status = "connecting"
        self.device_errors.clear()
        self._task = asyncio.create_task(self._run(hooks))

    async def stop(self) -> None:
        self.enabled = False
        task, self._task = self._task, None
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self.status = "stopped"

    # ---------------------------------------------------------- 상태

    def endpoint(self) -> str:
        return "?"

    def as_dict(self) -> dict:
        return {
            "protocol": self.protocol,
            "available": True,
            "enabled": self.enabled,
            "port": self.endpoint(),
            "baudrate": None,
            "status": self.status,
            "last_error": self.last_error,
            "last_rx": self.last_rx,
            # 수동 프레임 드라이버와 같은 키 — 응답 수 / 실패 수
            "frames_rx": self.polls_ok,
            "frames_bad": self.polls_failed,
            "bytes_rx": self.bytes_rx,
            "bytes_tx": self.bytes_tx,
            "polls_ok": self.polls_ok,
            "polls_failed": self.polls_failed,
            "timeouts": self.timeouts,
            "exceptions": self.exceptions,
            "cycle_ms": self.cycle_ms,
            "poll_interval_ms": round(self.poll_interval_s * 1000),
            "response_timeout_ms": round(self.response_timeout_s * 1000),
            "device_errors": [
                {"slave": s, "error": e} for s, e in sorted(self.device_errors.items())
            ],
        }

    # ---------------------------------------------------------- 전송 계층 (하위 클래스)

    async def _connect(self) -> None:
        raise NotImplementedError

    async def _close(self) -> None:
        raise NotImplementedError

    async def _transact(self, req: PollRequest) -> tuple[bytes, bytes]:
        """요청 1건 → (데이터 영역, 원시 응답 ADU).

        ResponseTimeout / modbus.ModbusError / ConnectionLost 를 올린다."""
        raise NotImplementedError

    # ---------------------------------------------------------- 폴링 루프

    async def _run(self, hooks: DriverHooks) -> None:
        backoff = 1.0
        while self.enabled:
            try:
                await self._connect()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.status = "error"
                self.last_error = f"연결 실패 ({self.endpoint()}): {type(exc).__name__}: {exc}"
                self._report(hooks, "connect_error")
                print(f"[{self.protocol}] {self.last_error} — {backoff:.1f}s 후 재시도", flush=True)
                await asyncio.sleep(min(backoff, 5.0))
                backoff = min(backoff * 1.7, 5.0)
                continue
            backoff = 1.0
            self.status = "connected"
            self.last_error = None
            print(f"[{self.protocol}] 연결됨: {self.endpoint()}", flush=True)
            try:
                while self.enabled:
                    t0 = time.monotonic()
                    plan = list(hooks.poll_plan() if hooks.poll_plan else [])
                    for req in plan:
                        if not self.enabled:
                            break
                        await self._poll_one(req, hooks)
                    elapsed = time.monotonic() - t0
                    if plan:
                        self.cycle_ms = round(elapsed * 1000, 1)
                    await asyncio.sleep(max(0.01, self.poll_interval_s - elapsed))
            except asyncio.CancelledError:
                raise
            except ConnectionLost as exc:
                self.status = "error"
                self.last_error = f"연결 끊김: {exc}"
                self._report(hooks, "connect_error")
                print(f"[{self.protocol}] {self.last_error} — 재연결 시도", flush=True)
                await asyncio.sleep(1.0)
            finally:
                with contextlib.suppress(Exception):
                    await self._close()
        self.status = "stopped"

    async def _poll_one(self, req: PollRequest, hooks: DriverHooks) -> None:
        try:
            data, raw = await self._transact(req)
        except ResponseTimeout as exc:
            self.timeouts += 1
            self._fail(req, hooks, "timeout", f"응답 없음 — {exc}")
            return
        except modbus.ModbusError as exc:
            if exc.exception_code is not None:
                self.exceptions += 1
                self._fail(req, hooks, "modbus_exception", str(exc))
            else:
                self._fail(req, hooks, "bad_response", str(exc))
            return
        self.polls_ok += 1
        self.last_rx = time.time()
        self.device_errors.pop(req.slave, None)
        if hooks.on_response:
            try:
                await hooks.on_response(req.slave, data, raw, self.protocol)
            except Exception as exc:  # 파이프라인 오류가 폴링 루프를 죽이면 안 됨
                print(f"[{self.protocol}] slave {req.slave} 응답 처리 실패: {type(exc).__name__}: {exc}", flush=True)

    def _fail(self, req: PollRequest, hooks: DriverHooks, reason: str, message: str) -> None:
        self.polls_failed += 1
        detail = f"slave {req.slave} FC{req.function:02d} @{req.start}×{req.count}: {message}"
        self.device_errors[req.slave] = message
        self.last_error = detail
        self._report(hooks, reason)

    @staticmethod
    def _report(hooks: DriverHooks, reason: str) -> None:
        if hooks.on_error:
            with contextlib.suppress(Exception):
                hooks.on_error(reason)


# ====================================================================== RTU

class ModbusRtuMaster(PollingMaster):
    """시리얼(RS-485/232) Modbus RTU 마스터."""

    protocol = "modbus_rtu"

    def __init__(self) -> None:
        super().__init__()
        self.port: str | None = None
        self.baudrate = 9600
        self._bytesize = 8
        self._parity = "N"
        self._stopbits = 1
        self._ser = None

    def configure(self, cfg: dict) -> None:
        super().configure(cfg)
        self.port = cfg.get("port")
        self.baudrate = int(cfg.get("baudrate") or 9600)
        self._bytesize = int(cfg.get("data_bits") or 8)
        self._parity = (cfg.get("parity") or "N").upper()
        self._stopbits = int(cfg.get("stop_bits") or 1)

    def endpoint(self) -> str:
        return self.port or "?"

    def as_dict(self) -> dict:
        d = super().as_dict()
        d["available"] = _HAVE_SERIAL
        d["baudrate"] = self.baudrate
        return d

    @property
    def inter_frame_gap_s(self) -> float:
        """t3.5 — 프레임 사이 최소 무신호 시간. 19200bps 초과는 1.75ms 고정 (Modbus 직렬 규격)."""
        if self.baudrate > 19200:
            return 0.00175
        bits_per_char = 1 + self._bytesize + (0 if self._parity == "N" else 1) + self._stopbits
        return 3.5 * bits_per_char / self.baudrate

    def _open_port(self):
        if not _HAVE_SERIAL or serial is None:
            raise RuntimeError("pyserial이 설치되지 않았습니다")
        parity = {"N": serial.PARITY_NONE, "E": serial.PARITY_EVEN, "O": serial.PARITY_ODD}.get(
            self._parity, serial.PARITY_NONE)
        ser = serial.Serial()
        ser.port = self.port
        ser.baudrate = self.baudrate
        ser.bytesize = serial.EIGHTBITS if self._bytesize == 8 else serial.SEVENBITS
        ser.parity = parity
        ser.stopbits = serial.STOPBITS_TWO if self._stopbits == 2 else serial.STOPBITS_ONE
        ser.timeout = 0          # 논블로킹 읽기 — 이벤트 루프를 막지 않는다
        ser.write_timeout = 1
        ser.open()
        return ser

    async def _connect(self) -> None:
        self._ser = self._open_port()

    async def _close(self) -> None:
        ser, self._ser = self._ser, None
        if ser is not None:
            ser.close()

    async def _transact(self, req: PollRequest) -> tuple[bytes, bytes]:
        ser = self._ser
        adu = modbus.build_rtu_request(req.slave, req.function, req.start, req.count)
        need = modbus.rtu_response_length(req.function, req.count)
        try:
            ser.reset_input_buffer()     # 이전 요청의 늦은 응답·노이즈 제거
            ser.write(adu)
        except Exception as exc:
            raise ConnectionLost(f"쓰기 오류: {exc}") from exc
        self.bytes_tx += len(adu)

        buf = bytearray()
        deadline = time.monotonic() + self.response_timeout_s
        try:
            while True:
                chunk = ser.read(need - len(buf))
                if chunk:
                    buf += chunk
                if len(buf) >= modbus.RTU_EXCEPTION_LENGTH and buf[1] & 0x80:
                    buf = buf[:modbus.RTU_EXCEPTION_LENGTH]
                    break
                if len(buf) >= need:
                    break
                if chunk:
                    continue        # 바이트가 들어오는 중 — 쉬지 않고 바로 이어 읽는다
                if time.monotonic() >= deadline:
                    self.bytes_rx += len(buf)
                    part = f", 부분 응답 {len(buf)}/{need}B" if buf else ""
                    raise ResponseTimeout(f"{round(self.response_timeout_s * 1000)}ms 초과{part}")
                await asyncio.sleep(0.002)
        except ResponseTimeout:
            raise
        except Exception as exc:
            raise ConnectionLost(f"읽기 오류: {exc}") from exc
        self.bytes_rx += len(buf)
        raw = bytes(buf)
        try:
            data = modbus.parse_rtu_response(raw, req.slave, req.function, req.count)
        finally:
            await asyncio.sleep(self.inter_frame_gap_s)   # 다음 요청 전 t3.5 확보
        return data, raw


# ====================================================================== TCP

class ModbusTcpMaster(PollingMaster):
    """Modbus TCP 마스터 (클라이언트). unit id = 기기 슬레이브 주소.

    RS-485 ↔ TCP 게이트웨이 1대 뒤에 여러 기기가 있는 구성을 기본으로 한다.
    """

    protocol = "modbus_tcp"

    def __init__(self) -> None:
        super().__init__()
        self.host = "127.0.0.1"
        self.tcp_port = 502
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._txn = 0

    def configure(self, cfg: dict) -> None:
        super().configure(cfg)
        self.host = str(cfg.get("tcp_host") or "127.0.0.1")
        self.tcp_port = int(cfg.get("tcp_port") or 502)

    def endpoint(self) -> str:
        return f"{self.host}:{self.tcp_port}"

    async def _connect(self) -> None:
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.tcp_port), CONNECT_TIMEOUT_S)
        sock = self._writer.get_extra_info("socket")
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    async def _close(self) -> None:
        writer, self._writer, self._reader = self._writer, None, None
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(writer.wait_closed(), 1.0)

    async def _transact(self, req: PollRequest) -> tuple[bytes, bytes]:
        reader, writer = self._reader, self._writer
        self._txn = (self._txn + 1) & 0xFFFF
        adu = modbus.build_tcp_request(self._txn, req.slave, req.function, req.start, req.count)
        try:
            writer.write(adu)
            await writer.drain()
        except Exception as exc:
            raise ConnectionLost(f"쓰기 오류: {exc}") from exc
        self.bytes_tx += len(adu)

        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.response_timeout_s
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise ResponseTimeout(f"{round(self.response_timeout_s * 1000)}ms 초과")
            try:
                header = await asyncio.wait_for(reader.readexactly(modbus.MBAP_LEN), remaining)
                _txn, _proto, length, _unit = modbus.parse_mbap(header)
                if not (2 <= length <= 254):
                    raise ConnectionLost(f"잘못된 MBAP 길이 {length} — 스트림 재동기화를 위해 재연결")
                body = await asyncio.wait_for(reader.readexactly(length - 1), remaining)
            except asyncio.TimeoutError:
                raise ResponseTimeout(f"{round(self.response_timeout_s * 1000)}ms 초과") from None
            except asyncio.IncompleteReadError as exc:
                raise ConnectionLost("상대가 연결을 닫았습니다") from exc
            except (ConnectionError, OSError) as exc:
                raise ConnectionLost(f"읽기 오류: {exc}") from exc
            raw = header + body
            self.bytes_rx += len(raw)
            if _txn != self._txn:
                continue   # 이전 요청에 대한 늦은 응답 — 버리고 계속 기다린다
            return modbus.parse_tcp_response(raw, self._txn, req.slave, req.function, req.count), raw
