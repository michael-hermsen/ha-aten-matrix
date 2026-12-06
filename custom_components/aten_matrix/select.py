"""Select platform: one entity per matrix output to choose its input."""

from typing import override

from serialx import SerialException

from homeassistant.components.select import SelectEntity
from homeassistant.const import CONF_DEVICE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .client import AtenMatrixClient
from .const import (
    CONF_INPUT_NAMES,
    CONF_MODEL,
    DOMAIN,
    MODEL_NAMES,
    MODELS,
    OPTION_OFF,
    AtenMatrixConfigEntry,
    default_input_name,
)
from .protocol import AtenProtocolError

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AtenMatrixConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one select per output."""
    ports = MODELS[entry.data[CONF_MODEL]]
    async_add_entities(
        AtenOutputSelect(entry, output) for output in range(1, ports + 1)
    )


class AtenOutputSelect(SelectEntity, RestoreEntity):
    """Choose which input a matrix output shows."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "output"

    def __init__(self, entry: AtenMatrixConfigEntry, output: int) -> None:
        """Initialize the entity."""
        self._client: AtenMatrixClient = entry.runtime_data
        self._output = output
        ports = MODELS[entry.data[CONF_MODEL]]
        names: list[str] = entry.options.get(CONF_INPUT_NAMES, [])
        self._input_names = [
            names[number - 1] if number <= len(names) else default_input_name(number)
            for number in range(1, ports + 1)
        ]
        self._attr_options = [*self._input_names, OPTION_OFF]
        self._attr_translation_placeholders = {"number": str(output)}
        self._attr_unique_id = f"{entry.entry_id}_output_{output}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer="ATEN",
            model=MODEL_NAMES[entry.data[CONF_MODEL]],
            name=entry.title,
            sw_version=self._client.firmware,
        )
        self._attr_extra_state_attributes = {
            "output": output,
            "port": entry.data[CONF_DEVICE].split("?", 1)[0],
        }

    @property
    @override
    def available(self) -> bool:
        """Return True while the serial connection is up."""
        return self._client.connected

    @property
    @override
    def assumed_state(self) -> bool:
        """The state is assumed until the matrix reports its own routing."""
        return not self._client.status_supported

    @property
    @override
    def current_option(self) -> str | None:
        """Return the selected input, or off."""
        if self._output in self._client.outputs_off:
            return OPTION_OFF
        input_port = self._client.routes.get(self._output)
        if input_port is None or not 1 <= input_port <= len(self._input_names):
            return None
        return self._input_names[input_port - 1]

    @override
    async def async_added_to_hass(self) -> None:
        """Subscribe to client updates and restore an assumed state."""
        await super().async_added_to_hass()
        self.async_on_remove(self._client.subscribe(self._handle_client_update))
        if self._client.status_supported or self._client.routes.get(self._output):
            return
        if (last := await self.async_get_last_state()) is None:
            return
        if last.state == OPTION_OFF:
            self._client.outputs_off.add(self._output)
        elif last.state in self._input_names:
            self._client.routes[self._output] = self._input_names.index(last.state) + 1

    @callback
    def _handle_client_update(self) -> None:
        self.async_write_ha_state()

    @override
    async def async_select_option(self, option: str) -> None:
        """Route the chosen input to this output, or switch it off."""
        if option not in self.options:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_option",
                translation_placeholders={"option": option},
            )
        try:
            if option == OPTION_OFF:
                await self._client.set_output_power(self._output, on=False)
                return
            if self._output in self._client.outputs_off:
                await self._client.set_output_power(self._output, on=True)
            await self._client.switch(self._input_names.index(option) + 1, self._output)
        except AtenProtocolError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_rejected",
                translation_placeholders={"error": str(err)},
            ) from err
        except (OSError, SerialException, ConnectionError, TimeoutError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={"error": str(err)},
            ) from err
