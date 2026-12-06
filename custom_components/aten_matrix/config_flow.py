"""Config flow for the ATEN matrix integration."""

from typing import Any, override

import probatio
from serialx import SerialException

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_DEVICE
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    SerialPortSelector,
    TextSelector,
)

from .client import AtenMatrixClient
from .const import (
    CONF_INPUT_NAMES,
    CONF_MODEL,
    DEFAULT_MODEL,
    DOMAIN,
    LOGGER,
    MODEL_NAMES,
    MODELS,
    default_input_name,
)


async def _async_attempt_connect(port: str, ports: int) -> str | None:
    """Open the port and talk to the matrix; return an error key or None."""
    client = AtenMatrixClient(port, ports)
    try:
        await client.connect()
    except ValueError, ConnectionError, OSError, SerialException, TimeoutError:
        return "cannot_connect"
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected exception")
        return "unknown"
    await client.disconnect()
    return None


def _input_field(number: int) -> str:
    return f"input_{number}"


class AtenMatrixConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an ATEN matrix."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the serial port and model."""
        errors: dict[str, str] = {}

        if user_input is not None:
            port = user_input[CONF_DEVICE]
            model = user_input[CONF_MODEL]
            self._async_abort_entries_match({CONF_DEVICE: port})
            error = await _async_attempt_connect(port, MODELS[model])
            if error is None:
                return self.async_create_entry(
                    title=f"ATEN {model.upper()}",
                    data={CONF_DEVICE: port, CONF_MODEL: model},
                    options={
                        CONF_INPUT_NAMES: [
                            default_input_name(number)
                            for number in range(1, MODELS[model] + 1)
                        ]
                    },
                )
            errors["base"] = error

        schema = probatio.Schema(
            {
                probatio.Required(CONF_DEVICE): SerialPortSelector(),
                probatio.Required(CONF_MODEL, default=DEFAULT_MODEL): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=key, label=label)
                            for key, label in MODEL_NAMES.items()
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="model",
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> AtenMatrixOptionsFlow:
        """Create the options flow."""
        return AtenMatrixOptionsFlow()


class AtenMatrixOptionsFlow(OptionsFlowWithReload):
    """Let the user name the inputs."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the input names."""
        ports = MODELS[self.config_entry.data[CONF_MODEL]]
        errors: dict[str, str] = {}

        if user_input is not None:
            names = [
                str(user_input[_input_field(number)]).strip()
                for number in range(1, ports + 1)
            ]
            if any(not name for name in names):
                errors["base"] = "empty_name"
            elif len({name.casefold() for name in names}) != len(names):
                errors["base"] = "duplicate_name"
            elif any(name.casefold() == "off" for name in names):
                errors["base"] = "reserved_name"
            else:
                return self.async_create_entry(data={CONF_INPUT_NAMES: names})

        current: list[str] = self.config_entry.options.get(CONF_INPUT_NAMES, [])
        schema = probatio.Schema(
            {
                probatio.Required(
                    _input_field(number),
                    default=(
                        current[number - 1]
                        if number <= len(current)
                        else default_input_name(number)
                    ),
                ): TextSelector()
                for number in range(1, ports + 1)
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )
