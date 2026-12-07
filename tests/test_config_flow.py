"""Tests of the config, options, reconfigure and reauth flows."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

from ch_feedin_compensation import SourceAuthenticationError, SourceUnavailableError
import pytest

from custom_components.ch_feedin_compensation.const import CONF_ENTSOE_TOKEN, DOMAIN
from homeassistant.components.energy.data import (
    async_get_manager as async_get_energy_manager,
)
from homeassistant.components.recorder import Recorder
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import BASE_SNAPSHOT, ENERGY_ENTITY, make_entry

PLANT = {
    "technology": "photovoltaic",
    "capacity_kwp": 12.5,
    "self_consumption": True,
    "commissioning_date": "2021-04-01",
}
BILLING_LEGAL = {"billing_mode": "legal", "surcharge_rp": 0}
LEGAL = {
    "forced_rule": "auto",
    "provisional_price": "minimum",
    "provisional_difference": "estimate",
    "negative_spot": "pass_through",
}
TOKEN_FETCH = "ch_feedin_compensation.sources.spot.EntsoeClient.fetch"


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Do not set up the entry."""
    with patch(
        "custom_components.ch_feedin_compensation.async_setup_entry",
        return_value=True,
    ) as mock:
        yield mock


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Solar", "energy_entity": ENERGY_ENTITY}
    )
    assert result["step_id"] == "plant"
    return result["flow_id"]


async def _settings(hass: HomeAssistant, result: Any, **values: Any) -> Any:
    """Submit the final settings step."""
    assert result["step_id"] == "settings"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"demo_mode": False, "start_date": "2026-01-01", **values}
    )


async def test_full_flow_legal_with_token(
    recorder_mock: Recorder, hass: HomeAssistant, env: None
) -> None:
    """Legal billing; an invalid token is rejected first."""
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {**PLANT, "commissioning_date": "2099-01-01"}
    )
    assert result["errors"] == {"commissioning_date": "date_in_future"}
    result = await hass.config_entries.flow.async_configure(
        flow_id, {**PLANT, "smart_meter_since": "2020-01-01"}
    )
    assert result["errors"] == {"smart_meter_since": "smart_meter_before_commissioning"}
    result = await hass.config_entries.flow.async_configure(flow_id, PLANT)
    assert result["step_id"] == "billing"
    result = await hass.config_entries.flow.async_configure(
        flow_id, {**BILLING_LEGAL, "vat_rate_percent": 8.1}
    )
    assert result["step_id"] == "legal"
    with patch(TOKEN_FETCH, side_effect=SourceAuthenticationError("bad")):
        result = await hass.config_entries.flow.async_configure(
            flow_id, {**LEGAL, CONF_ENTSOE_TOKEN: "bad"}
        )
    assert result["errors"] == {CONF_ENTSOE_TOKEN: "invalid_auth"}
    with patch(TOKEN_FETCH, side_effect=SourceUnavailableError("down")):
        result = await hass.config_entries.flow.async_configure(
            flow_id, {**LEGAL, CONF_ENTSOE_TOKEN: "x"}
        )
    assert result["errors"] == {CONF_ENTSOE_TOKEN: "cannot_connect"}
    with patch(TOKEN_FETCH, return_value=[]):
        result = await hass.config_entries.flow.async_configure(
            flow_id, {**LEGAL, CONF_ENTSOE_TOKEN: "good"}
        )
    result = await _settings(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Solar"
    assert result["data"] == {"energy_entity": ENERGY_ENTITY, CONF_ENTSOE_TOKEN: "good"}
    snapshot = result["options"]["history"][0]
    assert snapshot["valid_from"] == "2026-01-01"
    assert snapshot["capacity_kwp"] == "12.5"
    assert snapshot["vat_rate_percent"] == "8.1"
    assert result["result"].unique_id == ENERGY_ENTITY


async def test_flow_fixed_price(
    recorder_mock: Recorder, hass: HomeAssistant, env: None
) -> None:
    """Fixed price billing."""
    flow_id = await _start(hass)
    await hass.config_entries.flow.async_configure(flow_id, PLANT)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"billing_mode": "custom_fixed", "surcharge_rp": 0}
    )
    assert result["step_id"] == "fixed"
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"fixed_price_chf_kwh": 0.11}
    )
    result = await _settings(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["history"][0]["fixed_price_chf_kwh"] == "0.11"


async def test_flow_price_entity(
    recorder_mock: Recorder, hass: HomeAssistant, env: None
) -> None:
    """Price from a sensor."""
    flow_id = await _start(hass)
    await hass.config_entries.flow.async_configure(flow_id, PLANT)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"billing_mode": "custom_entity", "surcharge_rp": 0}
    )
    assert result["step_id"] == "price_entity"
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"price_entity": "sensor.tariff"}
    )
    result = await _settings(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["price_entity"] == "sensor.tariff"
    assert result["options"]["history"][0]["fixed_price_chf_kwh"] is None


async def test_flow_already_configured(
    recorder_mock: Recorder, hass: HomeAssistant, env: None
) -> None:
    """The same energy sensor can be configured only once."""
    make_entry().add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Solar", "energy_entity": ENERGY_ENTITY}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure(
    recorder_mock: Recorder, hass: HomeAssistant, env: None
) -> None:
    """Change the energy sensor and token."""
    entry = make_entry()
    entry.add_to_hass(hass)
    other = make_entry()
    other._unique_id = "sensor.other"
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    with patch(TOKEN_FETCH, side_effect=SourceAuthenticationError("bad")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"energy_entity": "sensor.new_export", CONF_ENTSOE_TOKEN: "bad"},
        )
    assert result["errors"] == {CONF_ENTSOE_TOKEN: "invalid_auth"}
    with patch(TOKEN_FETCH, return_value=[]):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"energy_entity": "sensor.new_export", CONF_ENTSOE_TOKEN: "good"},
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {
        "energy_entity": "sensor.new_export",
        CONF_ENTSOE_TOKEN: "good",
    }
    assert entry.unique_id == "sensor.new_export"


async def test_reauth(recorder_mock: Recorder, hass: HomeAssistant, env: None) -> None:
    """A rejected token is replaced."""
    entry = make_entry(data={CONF_ENTSOE_TOKEN: "old"})
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    with patch(TOKEN_FETCH, side_effect=SourceAuthenticationError("bad")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTSOE_TOKEN: "still-bad"}
        )
    assert result["errors"] == {"base": "invalid_auth"}
    with patch(TOKEN_FETCH, return_value=[]):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTSOE_TOKEN: "new"}
        )
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_ENTSOE_TOKEN] == "new"


@pytest.mark.parametrize(
    ("mode", "step", "values", "key"),
    [
        ("legal", "legal", LEGAL, None),
        ("custom_fixed", "fixed", {"fixed_price_chf_kwh": 0.09}, None),
        ("custom_entity", "price_entity", {"price_entity": "sensor.p"}, "price_entity"),
    ],
)
async def test_options_add_snapshot(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    mode: str,
    step: str,
    values: dict,
    key: str | None,
) -> None:
    """The options flow adds a dated snapshot to the history."""
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "change"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"valid_from": "2099-01-01", **PLANT, "capacity_kwp": 40}
    )
    assert result["step_id"] == "billing"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"billing_mode": mode, "surcharge_rp": 0.5}
    )
    assert result["step_id"] == step
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], values
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    history = entry.options["history"]
    assert [s["valid_from"] for s in history] == ["2026-01-01", "2099-01-01"]
    assert history[1]["capacity_kwp"] == "40.0"
    assert history[1]["billing_mode"] == mode
    if key:
        assert entry.options[key] == "sensor.p"


async def test_options_invalid_and_replace(
    recorder_mock: Recorder, hass: HomeAssistant, env: None
) -> None:
    """Validation errors; same valid-from replaces the snapshot."""
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "change"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"valid_from": "2026-01-01", **PLANT, "commissioning_date": "2099-01-01"},
    )
    assert result["errors"] == {"commissioning_date": "date_in_future"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"valid_from": "2026-01-01", **PLANT, "capacity_kwp": 5}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], BILLING_LEGAL
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], LEGAL)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(entry.options["history"]) == 1
    assert entry.options["history"][0]["capacity_kwp"] == "5.0"
    assert BASE_SNAPSHOT["capacity_kwp"] == "12"


async def test_settings_and_defaults(
    recorder_mock: Recorder, hass: HomeAssistant, env: None
) -> None:
    """Settings are stored as general options; the previous statistic is suggested."""
    manager = await async_get_energy_manager(hass)
    await manager.async_update(
        {
            "energy_sources": [
                {
                    "type": "grid",
                    "stat_energy_from": None,
                    "stat_energy_to": ENERGY_ENTITY,
                    "stat_cost": None,
                    "entity_energy_price": None,
                    "number_energy_price": None,
                    "stat_compensation": None,
                    "entity_energy_price_export": None,
                    "number_energy_price_export": 0.1,
                    "cost_adjustment_day": 0,
                }
            ]
        }
    )
    flow_id = await _start(hass)
    await hass.config_entries.flow.async_configure(flow_id, PLANT)
    await hass.config_entries.flow.async_configure(flow_id, BILLING_LEGAL)
    result = await hass.config_entries.flow.async_configure(flow_id, LEGAL)
    schema = result["data_schema"].schema
    defaults = {str(k): k.default() for k in schema if callable(k.default)}
    suggested = {str(k): (k.description or {}).get("suggested_value") for k in schema}
    assert suggested["previous_statistic"] == f"{ENERGY_ENTITY}_compensation"
    assert defaults["demo_mode"] is True
    result = await _settings(
        hass,
        result,
        start_date="2027-01-01",
        demo_mode=True,
        previous_statistic=f"{ENERGY_ENTITY}_compensation",
    )
    assert result["options"]["start_date"] == "2027-01-01"
    assert result["options"]["demo_mode"] is True
    assert result["options"]["previous_statistic"] == f"{ENERGY_ENTITY}_compensation"

    entry = result["result"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"}
    )
    assert result["step_id"] == "settings"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"start_date": "2026-07-01", "demo_mode": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["start_date"] == "2026-07-01"
    assert entry.options["demo_mode"] is False
    assert "previous_statistic" not in entry.options
    assert len(entry.options["history"]) == 1
