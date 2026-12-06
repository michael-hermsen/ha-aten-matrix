"""Async RS-232 client for ATEN VanCryst matrix switches."""

import asyncio
from collections import deque
from collections.abc import Callable
import contextlib
import logging
import time

from serialx import Parity, SerialException, StopBits, open_serial_connection

from .protocol import (
    BAUDRATE,
    AtenProtocolError,
    MatrixStatus,
    acknowledgement,
    build_output_power,
    build_switch,
    encode,
    parse_status,
    split_lines,
)

_LOGGER = logging.getLogger(__name__)

#: Stop collecting a reply once the line has been quiet this long.
REPLY_IDLE_TIMEOUT = 0.35
#: Never wait longer than this for a reply.
REPLY_MAX_TIMEOUT = 2.0
#: Keep this many received lines for diagnostics.
HISTORY_SIZE = 50
RECONNECT_DELAYS = (2, 5, 10, 30, 60)

type StatusListener = Callable[[], None]


class AtenMatrixClient:
    """Keep a serial connection to the matrix and track its routing state."""

    def __init__(self, port: str, ports: int) -> None:
        """Initialize the client."""
        self.port = port
        self.ports = ports
        self.routes: dict[int, int | None] = dict.fromkeys(range(1, ports + 1))
        self.outputs_off: set[int] = set()
        self.firmware: str | None = None
        #: True once the matrix reported its routing itself (not just assumed).
        self.status_supported = False
        self.history: deque[tuple[float, str, str]] = deque(maxlen=HISTORY_SIZE)

        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._read_task: asyncio.Task[None] | None = None
        self._reconnect_task: asyncio.Task[None] | None = None
        self._command_lock = asyncio.Lock()
        self._reply_lines: list[str] | None = None
        self._line_event = asyncio.Event()
        self._listeners: list[StatusListener] = []
        self._closing = False

    @property
    def connected(self) -> bool:
        """Return True while the serial port is open."""
        return self._writer is not None and not self._writer.is_closing()

    def subscribe(self, listener: StatusListener) -> Callable[[], None]:
        """Register a callback for state or availability changes."""
        self._listeners.append(listener)

        def _unsubscribe() -> None:
            with contextlib.suppress(ValueError):
                self._listeners.remove(listener)

        return _unsubscribe

    async def connect(self) -> None:
        """Open the serial port and query the current status."""
        self._closing = False
        await self._open()
        try:
            # Acknowledgements make failures visible; harmless if unsupported.
            await self.send_command("echo on")
            await self.refresh()
        except OSError, SerialException, TimeoutError:
            await self.disconnect()
            raise

    async def disconnect(self) -> None:
        """Close the serial port and stop reconnecting."""
        self._closing = True
        for task in (self._reconnect_task, self._read_task):
            if task is not None and not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        self._reconnect_task = None
        self._read_task = None
        await self._close_writer()

    async def refresh(self) -> MatrixStatus:
        """Ask the matrix for its status and apply what could be parsed."""
        lines = await self.send_command("read")
        status = parse_status(lines, self.ports)
        self._apply_status(status)
        return status

    async def switch(self, input_port: int, output_port: int | None) -> None:
        """Route an input to one output, or to all outputs when None."""
        await self._send_checked(build_switch(input_port, output_port))
        targets = range(1, self.ports + 1) if output_port is None else (output_port,)
        for output in targets:
            self.routes[output] = input_port
            self.outputs_off.discard(output)
        self._notify()

    async def set_output_power(self, output_port: int, on: bool) -> None:
        """Switch an output on or off."""
        await self._send_checked(build_output_power(output_port, on))
        if on:
            self.outputs_off.discard(output_port)
        else:
            self.outputs_off.add(output_port)
        self._notify()

    async def send_command(self, command: str) -> list[str]:
        """Send a raw command and return the lines received in reply."""
        payload = encode(command)
        async with self._command_lock:
            if not self.connected or self._writer is None:
                raise ConnectionError(f"Serial port {self.port} is not connected")
            self._reply_lines = []
            self._line_event.clear()
            self._record(">", command.strip())
            self._writer.write(payload)
            await self._writer.drain()
            try:
                await self._collect_reply()
            finally:
                lines, self._reply_lines = self._reply_lines or [], None
            return lines

    async def _send_checked(self, command: str) -> list[str]:
        lines = await self.send_command(command)
        if acknowledgement(lines) is False:
            raise AtenProtocolError(f"Matrix rejected '{command}': {lines}")
        # Some firmwares answer a switch with the new routing: keep that too.
        status = parse_status(lines, self.ports)
        if not status.is_empty:
            self._apply_status(status)
        return lines

    async def _collect_reply(self) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + REPLY_MAX_TIMEOUT
        while (remaining := deadline - loop.time()) > 0:
            try:
                async with asyncio.timeout(min(REPLY_IDLE_TIMEOUT, remaining)):
                    await self._line_event.wait()
            except TimeoutError:
                return
            self._line_event.clear()

    async def _open(self) -> None:
        self._reader, self._writer = await open_serial_connection(
            url=self.port,
            baudrate=BAUDRATE,
            bytesize=8,
            parity=Parity.NONE,
            stopbits=StopBits.ONE,
        )
        self._read_task = asyncio.create_task(
            self._read_loop(), name="aten_matrix reader"
        )
        _LOGGER.debug("Opened %s", self.port)
        self._notify()

    async def _close_writer(self) -> None:
        writer, self._writer, self._reader = self._writer, None, None
        if writer is not None:
            writer.close()
            with contextlib.suppress(OSError, SerialException):
                await writer.wait_closed()
        self._notify()

    async def _read_loop(self) -> None:
        assert self._reader is not None
        buffer = b""
        reason: str = "port closed"
        try:
            while chunk := await self._reader.read(256):
                lines, buffer = split_lines(buffer + chunk)
                for line in lines:
                    self._handle_line(line)
        except asyncio.CancelledError:
            raise
        except (OSError, SerialException, ConnectionError) as err:
            reason = str(err)
        _LOGGER.warning("Lost connection to %s: %s", self.port, reason)
        await self._close_writer()
        if not self._closing:
            self._reconnect_task = asyncio.create_task(
                self._reconnect_loop(), name="aten_matrix reconnect"
            )

    def _handle_line(self, line: str) -> None:
        self._record("<", line)
        if self._reply_lines is not None:
            self._reply_lines.append(line)
            self._line_event.set()
            return
        # Unsolicited output, e.g. after a front panel or IR change.
        status = parse_status([line], self.ports)
        if not status.is_empty:
            self._apply_status(status)

    async def _reconnect_loop(self) -> None:
        attempt = 0
        while not self._closing:
            delay = RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)]
            await asyncio.sleep(delay)
            try:
                await self._open()
                await self.refresh()
            except (OSError, SerialException, TimeoutError, ConnectionError) as err:
                attempt += 1
                _LOGGER.debug("Reconnect to %s failed: %s", self.port, err)
                await self._close_writer()
                continue
            _LOGGER.info("Reconnected to %s", self.port)
            return

    def _apply_status(self, status: MatrixStatus) -> None:
        if status.firmware:
            self.firmware = status.firmware
        if status.routes or status.outputs_off:
            self.status_supported = True
        for output, input_port in status.routes.items():
            self.routes[output] = input_port
        for output in status.outputs_off:
            self.outputs_off.add(output)
        for output in status.routes:
            self.outputs_off.discard(output)
        self._notify()

    def _record(self, direction: str, line: str) -> None:
        self.history.append((time.time(), direction, line))

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()
