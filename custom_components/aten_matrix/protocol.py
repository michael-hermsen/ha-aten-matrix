"""Pure protocol helpers for ATEN VanCryst matrix switches (no Home Assistant imports).

ATEN VM0404 / VM0404H(A) / VM0808 matrices share an ASCII RS-232 protocol:

* ``sw i02 o01``  - route input 2 to output 1 (audio + video)
* ``sw i02 o*``   - route input 2 to all outputs
* ``sw o01 off``  - switch output 1 off, ``sw o01 on`` switches it back on
* ``read``        - report status / firmware information
* ``echo on``     - make the matrix acknowledge every command

Every command is terminated with CR LF. With echo enabled the matrix answers
``Command OK`` or ``Command incorrect``.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
import re

LINE_TERMINATOR = b"\r\n"
BAUDRATE = 19200

ACK_OK = "command ok"
ACK_ERROR = "command incorrect"

# Status lines are reported in slightly different shapes depending on firmware.
# All patterns are matched case-insensitively against one line at a time.
_ROUTE_PATTERNS: tuple[re.Pattern[str], ...] = (
    # "Out01: In03, Out ON , CEC OFF," (VM0404HA firmware V1.1.105 ``read``)
    re.compile(
        r"\bout\s*0?(?P<output>\d{1,2})\s*[:=]\s*in\s*0?(?P<input>\d{1,2})\b",
        re.IGNORECASE,
    ),
    # "o01 i02", "o 01 i 02", "O01:I02"
    re.compile(
        r"\bo\s*0?(?P<output>\d{1,2})\s*[:,\-]?\s*i\s*0?(?P<input>\d{1,2})\b",
        re.IGNORECASE,
    ),
    # "i02 o01" (command echo / some firmwares)
    re.compile(
        r"\bi\s*0?(?P<input>\d{1,2})\s*[:,\-]?\s*o\s*0?(?P<output>\d{1,2})\b",
        re.IGNORECASE,
    ),
    # "Output 01 ... Input 02" / "Output1 = Input2"
    re.compile(
        r"\boutput\s*0?(?P<output>\d{1,2})\b\D{0,20}?\binput\s*0?(?P<input>\d{1,2})\b",
        re.IGNORECASE,
    ),
)
# Only "o01 off" / "output 01 off" directly - "audio off" further on a route line
# must not mark the whole output as off.
_OFF_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bo\s*0?(?P<output>\d{1,2})\s*[:=]?\s*off\b", re.IGNORECASE),
    re.compile(r"\boutput\s*0?(?P<output>\d{1,2})\s*[:=]?\s*off\b", re.IGNORECASE),
    # "Out01: In03, Out OFF , CEC OFF," - only the "Out OFF" field, not "CEC OFF"
    re.compile(
        r"\bout\s*0?(?P<output>\d{1,2})\s*[:=][^,]*,\s*out\s+off\b", re.IGNORECASE
    ),
)
_FIRMWARE_PATTERN = re.compile(
    r"\b(?:f/?w|firmware)(?:\s*version)?\b[\s:=]{0,10}(?P<version>[vV]?\d[\w.\-]*)",
    re.IGNORECASE,
)


class AtenProtocolError(Exception):
    """Raised when the matrix rejects a command."""


def build_switch(input_port: int, output_port: int | None) -> str:
    """Return the command routing ``input_port`` to ``output_port`` (None = all)."""
    _validate_port(input_port)
    output = "o*" if output_port is None else f"o{_validate_port(output_port):02d}"
    return f"sw i{input_port:02d} {output}"


def build_output_power(output_port: int, on: bool) -> str:
    """Return the command switching an output on or off."""
    return f"sw o{_validate_port(output_port):02d} {'on' if on else 'off'}"


def encode(command: str) -> bytes:
    """Encode a command for the wire."""
    command = command.strip()
    if not command:
        raise ValueError("Empty command")
    if any(char in command for char in "\r\n"):
        raise ValueError("Command must be a single line")
    return command.encode("ascii") + LINE_TERMINATOR


def split_lines(buffer: bytes) -> tuple[list[str], bytes]:
    """Split received bytes into complete lines and the unfinished remainder."""
    parts = re.split(rb"\r\n|\r|\n", buffer)
    remainder = parts.pop()
    lines = [part.decode("ascii", errors="replace").strip() for part in parts]
    return [line for line in lines if line], remainder


def acknowledgement(lines: Iterable[str]) -> bool | None:
    """Return True for ``Command OK``, False for ``Command incorrect``, else None."""
    for line in lines:
        lowered = line.lower()
        if ACK_ERROR in lowered:
            return False
        if ACK_OK in lowered:
            return True
    return None


@dataclass
class MatrixStatus:
    """Routing state parsed from matrix output."""

    routes: dict[int, int] = field(default_factory=dict)
    outputs_off: set[int] = field(default_factory=set)
    firmware: str | None = None

    @property
    def is_empty(self) -> bool:
        """Return True when nothing useful was parsed."""
        return not self.routes and not self.outputs_off and self.firmware is None


def parse_status(lines: Iterable[str], ports: int) -> MatrixStatus:
    """Parse routing information from status (``read``) output.

    Lines that are plain command echoes (``sw ...``) are ignored, so a command
    echo is never mistaken for a status report.
    """
    status = MatrixStatus()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.lower().startswith("sw "):
            continue
        if status.firmware is None and (match := _FIRMWARE_PATTERN.search(stripped)):
            status.firmware = match.group("version")
        if _parse_off(stripped, ports, status):
            continue
        for pattern in _ROUTE_PATTERNS:
            if _parse_routes(pattern, stripped, ports, status):
                break
    return status


def _parse_off(line: str, ports: int, status: MatrixStatus) -> bool:
    for pattern in _OFF_PATTERNS:
        if (match := pattern.search(line)) is None:
            continue
        output = int(match.group("output"))
        if 1 <= output <= ports:
            status.outputs_off.add(output)
            status.routes.pop(output, None)
            return True
    return False


def _parse_routes(
    pattern: re.Pattern[str], line: str, ports: int, status: MatrixStatus
) -> bool:
    found = False
    for match in pattern.finditer(line):
        output = int(match.group("output"))
        input_port = int(match.group("input"))
        if 1 <= output <= ports and 1 <= input_port <= ports:
            status.routes[output] = input_port
            status.outputs_off.discard(output)
            found = True
    return found


def _validate_port(port: int) -> int:
    if not 1 <= port <= 16:
        raise ValueError(f"Port {port} out of range")
    return port
