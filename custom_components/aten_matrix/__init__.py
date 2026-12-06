"""The ATEN matrix (RS-232) integration."""

from serialx import SerialException

from homeassistant.const import CONF_DEVICE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .client import AtenMatrixClient
from .const import CONF_MODEL, DOMAIN, MODELS, AtenMatrixConfigEntry
from .services import async_setup_services

PLATFORMS = [Platform.SELECT]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration-wide actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AtenMatrixConfigEntry) -> bool:
    """Set up an ATEN matrix from a config entry."""
    port: str = entry.data[CONF_DEVICE]
    client = AtenMatrixClient(port, MODELS[entry.data[CONF_MODEL]])

    try:
        await client.connect()
    except (OSError, SerialException, TimeoutError, ConnectionError) as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            # An ESPHome serial proxy URL can carry its API key in the query string
            translation_placeholders={"port": port.split("?", 1)[0]},
        ) from err

    entry.runtime_data = client

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AtenMatrixConfigEntry) -> bool:
    """Unload a config entry."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.disconnect()
    return unloaded
