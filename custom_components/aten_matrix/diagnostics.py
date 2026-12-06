"""Diagnostics for the ATEN matrix integration."""

from datetime import UTC, datetime
from typing import Any

from homeassistant.const import CONF_DEVICE
from homeassistant.core import HomeAssistant

from .const import AtenMatrixConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AtenMatrixConfigEntry
) -> dict[str, Any]:
    """Return diagnostics, including the recent serial traffic."""
    client = entry.runtime_data
    return {
        "entry": {
            "data": {
                **entry.data,
                # An ESPHome serial proxy URL can carry its API key
                CONF_DEVICE: entry.data[CONF_DEVICE].split("?", 1)[0],
            },
            "options": dict(entry.options),
        },
        "client": {
            "connected": client.connected,
            "firmware": client.firmware,
            "status_supported": client.status_supported,
            "routes": client.routes,
            "outputs_off": sorted(client.outputs_off),
        },
        "traffic": [
            {
                "time": datetime.fromtimestamp(timestamp, UTC).isoformat(),
                "direction": direction,
                "line": line,
            }
            for timestamp, direction, line in client.history
        ],
    }
