"""Fixtures for the ATEN matrix tests."""

import asyncio
from collections.abc import Generator
import re
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aten_matrix.const import CONF_INPUT_NAMES, CONF_MODEL, DOMAIN
from homeassistant.const import CONF_DEVICE
from homeassistant.core import HomeAssistant

PORT = "/dev/serial/by-id/usb-Prolific_Technology_Inc._USB-Serial_Controller-if00-port0"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in every test."""


@pytest.fixture(autouse=True)
def fast_replies() -> Generator[None]:
    """Do not wait long for replies that never come."""
    with (
        patch("custom_components.aten_matrix.client.REPLY_IDLE_TIMEOUT", 0.02),
        patch("custom_components.aten_matrix.client.REPLY_MAX_TIMEOUT", 0.2),
    ):
        yield


class FakeMatrix:
    """Very small simulation of an ATEN VM0404HA on the other end of the cable."""

    def __init__(self, ports: int = 4, report_status: bool = True) -> None:
        """Start with every output on input 1."""
        self.ports = ports
        self.report_status = report_status
        self.echo = False
        self.routes = dict.fromkeys(range(1, ports + 1), 1)
        self.off: set[int] = set()
        self.received: list[str] = []
        self.reader: asyncio.StreamReader | None = None
        self.fail_open = False

    def _reply(self, text: str) -> None:
        assert self.reader is not None
        self.reader.feed_data(text.encode() + b"\r\n")

    def handle(self, line: str) -> None:
        """Handle one command line from Home Assistant."""
        self.received.append(line)
        ok = True
        if line == "echo on":
            self.echo = True
        elif line == "read":
            if self.report_status:
                for output in range(1, self.ports + 1):
                    if output in self.off:
                        self._reply(f"o{output:02d} off")
                    else:
                        self._reply(f"o{output:02d} i{self.routes[output]:02d}")
                self._reply("F/W: V1.0.072")
        elif match := re.fullmatch(r"sw i(\d\d) o(\d\d|\*)", line):
            outputs = range(1, self.ports + 1) if match[2] == "*" else (int(match[2]),)
            for output in outputs:
                self.routes[output] = int(match[1])
        elif match := re.fullmatch(r"sw o(\d\d) (on|off)", line):
            output = int(match[1])
            if match[2] == "off":
                self.off.add(output)
            else:
                self.off.discard(output)
        else:
            ok = False
        if self.echo:
            self._reply("Command OK" if ok else "Command incorrect")


class FakeWriter:
    """Stand-in for the serial StreamWriter."""

    def __init__(self, matrix: FakeMatrix) -> None:
        """Initialize."""
        self._matrix = matrix
        self._closing = False
        self._buffer = b""

    def write(self, data: bytes) -> None:
        """Pass complete lines to the fake matrix."""
        self._buffer += data
        while b"\r\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\r\n", 1)
            self._matrix.handle(line.decode())

    async def drain(self) -> None:
        """Nothing to drain."""

    def is_closing(self) -> bool:
        """Return whether close was called."""
        return self._closing

    def close(self) -> None:
        """Close the fake port."""
        self._closing = True
        if self._matrix.reader is not None:
            self._matrix.reader.feed_eof()

    async def wait_closed(self) -> None:
        """Nothing to wait for."""


@pytest.fixture
def matrix() -> Generator[FakeMatrix]:
    """Patch the serial port with a fake matrix."""
    fake = FakeMatrix()

    async def _open(**kwargs: object) -> tuple[asyncio.StreamReader, FakeWriter]:
        if fake.fail_open:
            raise OSError("No such file or directory")
        fake.reader = asyncio.StreamReader()
        return fake.reader, FakeWriter(fake)

    with patch(
        "custom_components.aten_matrix.client.open_serial_connection",
        side_effect=_open,
    ):
        yield fake


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a configured matrix entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="ATEN VM0404",
        data={CONF_DEVICE: PORT, CONF_MODEL: "vm0404"},
        options={CONF_INPUT_NAMES: ["Nintendo", "PS4", "PS5", "PC"]},
    )


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant, config_entry: MockConfigEntry, matrix: FakeMatrix
) -> MockConfigEntry:
    """Set up the integration with the fake matrix."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
