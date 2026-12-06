"""Actions for the ATEN matrix integration."""

import contextlib

import probatio
from serialx import SerialException

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_COMMAND,
    ATTR_CONFIG_ENTRY_ID,
    DOMAIN,
    SERVICE_SEND_COMMAND,
    AtenMatrixConfigEntry,
)

SEND_COMMAND_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        probatio.Required(ATTR_COMMAND): cv.string,
    }
)


def _get_entry(hass: HomeAssistant, entry_id: str) -> AtenMatrixConfigEntry:
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_found",
            translation_placeholders={"entry_id": entry_id},
        )
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"title": entry.title},
        )
    return entry


async def _async_send_command(call: ServiceCall) -> ServiceResponse:
    entry = _get_entry(call.hass, call.data[ATTR_CONFIG_ENTRY_ID])
    command: str = call.data[ATTR_COMMAND]
    client = entry.runtime_data
    try:
        lines = await client.send_command(command)
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_command",
            translation_placeholders={"error": str(err)},
        ) from err
    except (OSError, SerialException, ConnectionError, TimeoutError) as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="communication_error",
            translation_placeholders={"error": str(err)},
        ) from err
    # A raw switch may change routing: re-read the status where supported.
    if command.strip().lower().startswith("sw"):
        with contextlib.suppress(
            OSError, SerialException, ConnectionError, TimeoutError
        ):
            await client.refresh()
    return {"command": command.strip(), "response": lines}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_COMMAND,
        _async_send_command,
        schema=SEND_COMMAND_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
