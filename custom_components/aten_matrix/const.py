"""Constants for the ATEN matrix integration."""

import logging

from homeassistant.config_entries import ConfigEntry

from .client import AtenMatrixClient

DOMAIN = "aten_matrix"
LOGGER = logging.getLogger(__package__)

CONF_MODEL = "model"
CONF_INPUT_NAMES = "input_names"

MODELS: dict[str, int] = {
    "vm0404": 4,
    "vm0808": 8,
}
MODEL_NAMES: dict[str, str] = {
    "vm0404": "VM0404 / VM0404H / VM0404HA (4×4)",
    "vm0808": "VM0808 / VM0808H / VM0808HA (8×8)",
}
DEFAULT_MODEL = "vm0404"

#: Option value used by the select entities for a switched-off output.
OPTION_OFF = "off"

SERVICE_SEND_COMMAND = "send_command"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_COMMAND = "command"

type AtenMatrixConfigEntry = ConfigEntry[AtenMatrixClient]


def default_input_name(number: int) -> str:
    """Return the default name of an input."""
    return f"Input {number}"
