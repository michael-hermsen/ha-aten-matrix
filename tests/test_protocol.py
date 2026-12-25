"""Tests for the pure ATEN protocol helpers."""

import importlib.util
from pathlib import Path
import sys

import pytest

# Load protocol.py on its own: it has no Home Assistant dependencies.
_PATH = Path(__file__).parents[1] / "custom_components" / "aten_matrix" / "protocol.py"
_SPEC = importlib.util.spec_from_file_location("aten_protocol", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
protocol = importlib.util.module_from_spec(_SPEC)
sys.modules["aten_protocol"] = protocol
_SPEC.loader.exec_module(protocol)


def test_build_switch() -> None:
    assert protocol.build_switch(2, 1) == "sw i02 o01"
    assert protocol.build_switch(4, None) == "sw i04 o*"


def test_build_output_power() -> None:
    assert protocol.build_output_power(3, on=False) == "sw o03 off"
    assert protocol.build_output_power(3, on=True) == "sw o03 on"


@pytest.mark.parametrize("port", [0, 17])
def test_port_range(port: int) -> None:
    with pytest.raises(ValueError):
        protocol.build_switch(port, 1)


def test_encode() -> None:
    assert protocol.encode(" read ") == b"read\r\n"
    with pytest.raises(ValueError):
        protocol.encode("")
    with pytest.raises(ValueError):
        protocol.encode("read\r\nsw i01 o01")


def test_split_lines_keeps_remainder() -> None:
    lines, rest = protocol.split_lines(b"Command OK\r\nsw i0")
    assert lines == ["Command OK"]
    assert rest == b"sw i0"
    lines, rest = protocol.split_lines(rest + b"1 o01\r\n\r\n")
    assert lines == ["sw i01 o01"]
    assert rest == b""


def test_acknowledgement() -> None:
    assert protocol.acknowledgement(["sw i01 o01", "Command OK"]) is True
    assert protocol.acknowledgement(["Command incorrect"]) is False
    assert protocol.acknowledgement(["something else"]) is None
    assert protocol.acknowledgement([]) is None


@pytest.mark.parametrize(
    ("lines", "routes"),
    [
        (["o01 i02", "o02 i03", "o03 i01", "o04 i04"], {1: 2, 2: 3, 3: 1, 4: 4}),
        (["Output 01 : Input 03"], {1: 3}),
        (["Output1 = Input2", "Output2 = Input2"], {1: 2, 2: 2}),
        (["O01:I04 video on audio off"], {1: 4}),
    ],
)
def test_parse_routes(lines: list[str], routes: dict[int, int]) -> None:
    status = protocol.parse_status(lines, 4)
    assert status.routes == routes
    assert not status.outputs_off


def test_parse_ignores_command_echo_and_out_of_range() -> None:
    status = protocol.parse_status(["sw i02 o01", "o09 i01", "o01 i09"], 4)
    assert status.is_empty


def test_parse_output_off() -> None:
    status = protocol.parse_status(["o01 i02", "o02 off", "Output 03 off"], 4)
    assert status.routes == {1: 2}
    assert status.outputs_off == {2, 3}


def test_parse_firmware() -> None:
    status = protocol.parse_status(["F/W: V1.0.072"], 4)
    assert status.firmware == "V1.0.072"
    assert not status.routes


# Real ``read`` reply of a VM0404HA with firmware V1.1.105 (25-12-2026).
VM0404HA_READ = [
    "read",
    "FW version:V1.1.105",
    "Out01: In03, Out ON , CEC OFF,",
    "Out02: In03, Out ON , CEC OFF,",
    "Out03: In03, Out ON , CEC OFF,",
    "Out04: In03, Out ON , CEC OFF,",
    "EDID mode: default",
    "Echo ON",
    "Pod OFF",
    "Button ON",
    "Command OK",
]


def test_parse_vm0404ha_read() -> None:
    status = protocol.parse_status(VM0404HA_READ, 4)
    assert status.routes == {1: 3, 2: 3, 3: 3, 4: 3}
    assert not status.outputs_off
    assert status.firmware == "V1.1.105"


def test_parse_vm0404ha_output_off() -> None:
    status = protocol.parse_status(
        ["Out01: In02, Out OFF , CEC OFF,", "Out02: In04, Out ON , CEC ON,"], 4
    )
    assert status.outputs_off == {1}
    assert status.routes == {2: 4}
