"""Tests for the ATEN matrix integration in Home Assistant."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aten_matrix.const import CONF_INPUT_NAMES, CONF_MODEL, DOMAIN
from custom_components.aten_matrix.diagnostics import async_get_config_entry_diagnostics
from homeassistant.components.select import (
    ATTR_OPTION,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, CONF_DEVICE, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError

from .conftest import PORT, FakeMatrix

OUTPUT_1 = "select.aten_vm0404_output_1"


async def test_config_flow_creates_entry(
    hass: HomeAssistant, matrix: FakeMatrix
) -> None:
    """A working port creates an entry with default input names."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEVICE: PORT, CONF_MODEL: "vm0404"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_DEVICE: PORT, CONF_MODEL: "vm0404"}
    assert result["options"] == {
        CONF_INPUT_NAMES: ["Input 1", "Input 2", "Input 3", "Input 4"]
    }
    assert "read" in matrix.received


async def test_config_flow_cannot_connect(
    hass: HomeAssistant, matrix: FakeMatrix
) -> None:
    """A port that cannot be opened shows an error and can be retried."""
    matrix.fail_open = True
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEVICE: PORT, CONF_MODEL: "vm0404"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    matrix.fail_open = False
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEVICE: PORT, CONF_MODEL: "vm0404"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_config_flow_already_configured(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """The same port cannot be added twice."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEVICE: PORT, CONF_MODEL: "vm0404"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_setup_reads_status(
    hass: HomeAssistant, setup_integration: MockConfigEntry, matrix: FakeMatrix
) -> None:
    """Routing reported by the matrix becomes the entity state."""
    assert setup_integration.state is ConfigEntryState.LOADED
    state = hass.states.get(OUTPUT_1)
    assert state is not None
    assert state.state == "Nintendo"
    assert state.attributes["options"] == ["Nintendo", "PS4", "PS5", "PC", "off"]
    assert not state.attributes.get("assumed_state")


async def test_setup_retries_when_port_missing(
    hass: HomeAssistant, config_entry: MockConfigEntry, matrix: FakeMatrix
) -> None:
    """A missing port puts the entry in setup retry."""
    matrix.fail_open = True
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_select_routes_input(
    hass: HomeAssistant, setup_integration: MockConfigEntry, matrix: FakeMatrix
) -> None:
    """Selecting an input sends the switch command."""
    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: OUTPUT_1, ATTR_OPTION: "PS5"},
        blocking=True,
    )
    assert "sw i03 o01" in matrix.received
    assert matrix.routes[1] == 3
    assert hass.states.get(OUTPUT_1).state == "PS5"


async def test_select_off_and_back_on(
    hass: HomeAssistant, setup_integration: MockConfigEntry, matrix: FakeMatrix
) -> None:
    """Off switches the output off; a new input switches it on again."""
    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: OUTPUT_1, ATTR_OPTION: "off"},
        blocking=True,
    )
    assert "sw o01 off" in matrix.received
    assert hass.states.get(OUTPUT_1).state == "off"

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: OUTPUT_1, ATTR_OPTION: "PS4"},
        blocking=True,
    )
    assert matrix.received[-2:] == ["sw o01 on", "sw i02 o01"]
    assert hass.states.get(OUTPUT_1).state == "PS4"


async def test_assumed_state_without_status(
    hass: HomeAssistant, config_entry: MockConfigEntry, matrix: FakeMatrix
) -> None:
    """Without a parseable status the state is assumed and set optimistically."""
    matrix.report_status = False
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(OUTPUT_1)
    assert state.state == "unknown"
    assert state.attributes["assumed_state"] is True

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: OUTPUT_1, ATTR_OPTION: "PC"},
        blocking=True,
    )
    assert hass.states.get(OUTPUT_1).state == "PC"


async def test_send_command_returns_reply(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """The raw action returns the lines the matrix sent back."""
    response = await hass.services.async_call(
        DOMAIN,
        "send_command",
        {"config_entry_id": setup_integration.entry_id, "command": "read"},
        blocking=True,
        return_response=True,
    )
    assert response["command"] == "read"
    assert "o01 i01" in response["response"]
    assert "Command OK" in response["response"]


async def test_send_command_unknown_entry(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """An unknown config entry is a validation error."""
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "send_command",
            {"config_entry_id": "nope", "command": "read"},
            blocking=True,
            return_response=True,
        )


async def test_options_flow_renames_inputs(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Renaming inputs reloads the entry with the new option names."""
    result = await hass.config_entries.options.async_init(setup_integration.entry_id)
    assert result["type"] is FlowResultType.FORM

    bad = {"input_1": "A", "input_2": "a", "input_3": "C", "input_4": "D"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], bad)
    assert result["errors"] == {"base": "duplicate_name"}

    good = {"input_1": "Switch", "input_2": "PS4", "input_3": "PS5", "input_4": "PC"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], good)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    state = hass.states.get(OUTPUT_1)
    assert state.state == "Switch"
    assert state.attributes["options"][0] == "Switch"


async def test_unload(hass: HomeAssistant, setup_integration: MockConfigEntry) -> None:
    """Unloading closes the port and makes the entities unavailable."""
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    await hass.async_block_till_done()
    assert setup_integration.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(OUTPUT_1).state == STATE_UNAVAILABLE


async def test_diagnostics(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Diagnostics show the routing and the recent traffic."""
    result = await async_get_config_entry_diagnostics(hass, setup_integration)
    assert result["client"]["connected"] is True
    assert result["client"]["firmware"] == "V1.0.072"
    assert result["client"]["routes"][1] == 1
    assert any(item["line"] == "read" for item in result["traffic"])
