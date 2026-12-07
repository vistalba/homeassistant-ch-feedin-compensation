"""Diagnostics, store, actions and coordinator edge cases."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from ch_feedin_compensation import (
    FxRate,
    SourceAuthenticationError,
    SourceUnavailableError,
    SpotPrice,
)
from ch_feedin_compensation.sources import RmpFetchResult
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.ch_feedin_compensation.const import CONF_ENTSOE_TOKEN, DOMAIN
from custom_components.ch_feedin_compensation.store import deserialize, serialize
from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from .conftest import (
    BASE_SNAPSHOT,
    PUBLISHED_Q3,
    hours,
    import_energy,
    local,
    make_entry,
)

SPOT_FETCH = "ch_feedin_compensation.sources.spot.FallbackSpotSource.fetch"
FX_FETCH = "ch_feedin_compensation.sources.fx.FallbackFxSource.fetch"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture
async def loaded(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> MockConfigEntry:
    """A loaded entry with two days of energy."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    await import_energy(hass, local(2026, 9, 1), local(2026, 9, 3, 12))
    entry = make_entry(data={CONF_ENTSOE_TOKEN: "secret"})
    await _setup(hass, entry)
    return entry


async def test_diagnostics_redacts_token(
    loaded: MockConfigEntry, hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """The token is redacted."""
    result = await get_diagnostics_for_config_entry(hass, hass_client, loaded)
    assert result["entry"]["data"][CONF_ENTSOE_TOKEN] == "**REDACTED**"
    assert result["statistic_id"] == f"{DOMAIN}:compensation_01testentry"
    assert result["state"]["last_report"]["quarters"][0]["quarter"] == "2026-Q3"
    assert "secret" not in str(result)


async def test_store_roundtrip_and_reload(
    loaded: MockConfigEntry, hass: HomeAssistant
) -> None:
    """The cache survives a reload."""
    cache = loaded.runtime_data.cache.data
    cache.spot[local(2026, 9, 1)] = SpotPrice(local(2026, 9, 1), 15, Decimal("12.5"))
    cache.fx[local(2026, 9, 1).date()] = FxRate(
        local(2026, 9, 1).date(), Decimal("0.93"), "SNB"
    )
    cache.manual_rmp["2026-Q4"] = Decimal(70)
    raw = serialize(cache)
    assert serialize(deserialize(raw)) == raw
    await loaded.runtime_data.cache.async_save()
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert loaded.runtime_data.cache.data.manual_rmp == {"2026-Q4": Decimal(70)}
    assert loaded.runtime_data.cache.data.rmp.etag == "etag-1"
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert loaded.state is ConfigEntryState.NOT_LOADED


async def test_action_validation(loaded: MockConfigEntry, hass: HomeAssistant) -> None:
    """Invalid action calls raise translated errors."""
    calls = [
        (
            "backfill",
            {"config_entry_id": "missing", "start": "2026-01-01"},
            "entry_not_found",
        ),
        (
            "backfill",
            {
                "config_entry_id": loaded.entry_id,
                "start": "2026-09-02",
                "end": "2026-09-01",
            },
            "end_before_start",
        ),
        (
            "backfill",
            {"config_entry_id": loaded.entry_id, "start": "2027-01-01"},
            "empty_range",
        ),
        (
            "set_reference_price",
            {"config_entry_id": loaded.entry_id, "quarter": "Q5", "price_chf_mwh": 1},
            "invalid_quarter",
        ),
    ]
    for service, data, key in calls:
        with pytest.raises(Exception) as err:  # noqa: PT011
            await hass.services.async_call(
                DOMAIN,
                service,
                data,
                blocking=True,
                return_response=service == "backfill",
            )
        assert getattr(err.value, "translation_key", None) == key, service
    await hass.config_entries.async_unload(loaded.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "refresh_reference_prices",
            {"config_entry_id": loaded.entry_id},
            blocking=True,
        )
    assert err.value.translation_key == "entry_not_loaded"


async def test_refresh_action_and_source_errors(
    loaded: MockConfigEntry,
    hass: HomeAssistant,
    mock_rmp: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The refresh action downloads unconditionally; failures are recorded."""
    mock_rmp.reset_mock()
    mock_rmp.return_value = RmpFetchResult(PUBLISHED_Q3, "etag-2", None, "u")
    await hass.services.async_call(
        DOMAIN,
        "refresh_reference_prices",
        {"config_entry_id": loaded.entry_id},
        blocking=True,
    )
    assert mock_rmp.call_args.args == (None, None)
    coordinator = loaded.runtime_data.coordinator
    assert coordinator.data.latest_quarter is not None
    assert str(coordinator.data.latest_quarter) == "2026-Q3"

    # Not modified: nothing changes.
    mock_rmp.return_value = RmpFetchResult(None, "etag-2", None, "u")
    freezer.tick(timedelta(days=2))
    await coordinator.async_refresh()
    assert str(coordinator.data.latest_quarter) == "2026-Q3"

    mock_rmp.side_effect = SourceUnavailableError("down")
    freezer.tick(timedelta(days=2))
    await coordinator.async_refresh()
    assert "reference_prices" in coordinator.data.errors
    state = hass.states.get("sensor.solar_reference_market_price")
    assert float(state.state) == pytest.approx(0.0854)


async def test_spot_auth_error_starts_reauth(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """An ENTSO-E auth failure starts reauth; Energy-Charts failure is recorded."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    await import_energy(hass, local(2026, 9, 2), local(2026, 9, 3, 12))
    entry = make_entry(
        {**BASE_SNAPSHOT, "forced_rule": "spot"}, data={CONF_ENTSOE_TOKEN: "bad"}
    )
    with (
        patch(
            "ch_feedin_compensation.sources.spot.EntsoeClient.fetch",
            AsyncMock(side_effect=SourceAuthenticationError("401")),
        ),
        patch(
            "ch_feedin_compensation.sources.spot.EnergyChartsClient.fetch",
            AsyncMock(side_effect=SourceUnavailableError("down")),
        ),
        patch(FX_FETCH, AsyncMock(side_effect=SourceUnavailableError("fx down"))),
    ):
        await _setup(hass, entry)
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == SOURCE_REAUTH for f in flows)
    errors = entry.runtime_data.coordinator.data.errors
    assert "spot" in errors
    assert "fx" in errors
    price = hass.states.get("sensor.solar_feed_in_price")
    assert price.attributes["status"] == "pending"


async def test_spot_with_quarter_hours(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """15-minute spot prices are combined with 5-minute statistics."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    start, end = local(2026, 9, 3, 9), local(2026, 9, 3, 12)
    await import_energy(hass, start, end)
    spot = [
        SpotPrice(start + timedelta(minutes=15 * i), 15, Decimal(40 + i))
        for i in range(4 * 24 * 3)
    ]
    fx = [
        FxRate(start.date() - timedelta(days=d), Decimal("0.95"), "ECB")
        for d in range(5)
    ]
    with (
        patch(SPOT_FETCH, AsyncMock(return_value=spot)),
        patch(FX_FETCH, AsyncMock(return_value=fx)),
    ):
        entry = make_entry({**BASE_SNAPSHOT, "forced_rule": "spot"})
        await _setup(hass, entry)
    data = entry.runtime_data.coordinator.data
    assert data.spot_now is not None
    assert data.spot_now_chf_kwh is not None
    state = hass.states.get("sensor.solar_feed_in_price")
    assert state.attributes["fx_source"] == "ECB"


async def test_custom_entity_price(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """The hourly mean of a price sensor is used."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    start, end = local(2026, 9, 2), local(2026, 9, 3, 12)
    energy = await import_energy(hass, start, end)
    metadata = StatisticMetaData(
        mean_type=StatisticMeanType.ARITHMETIC,
        has_sum=False,
        name="Tariff",
        source="recorder",
        statistic_id="sensor.tariff",
        unit_class=None,
        unit_of_measurement="CHF/kWh",
    )
    async_import_statistics(
        hass,
        metadata,
        [StatisticData(start=h, mean=0.1, min=0.1, max=0.1) for h in hours(start, end)],
    )
    entry = make_entry(
        {**BASE_SNAPSHOT, "billing_mode": "custom_entity", "vat_rate_percent": "8.1"},
        options={"price_entity": "sensor.tariff"},
    )
    await _setup(hass, entry)
    total = entry.runtime_data.coordinator.engine.state.total_chf
    assert float(total) == pytest.approx(sum(energy.values()) * 0.1 * 1.081, abs=0.01)


async def test_options_past_date_offers_recalculation(
    loaded: MockConfigEntry,
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    issue_registry: ir.IssueRegistry,
) -> None:
    """A change valid from a past day offers a recalculation with preview."""
    assert await async_setup_component(hass, "repairs", {})
    result = await hass.config_entries.options.async_init(loaded.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "change"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "valid_from": "2026-09-02",
            "technology": "photovoltaic",
            "capacity_kwp": 12,
            "self_consumption": True,
            "commissioning_date": "2020-05-01",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"billing_mode": "custom_fixed", "surcharge_rp": 0}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"fixed_price_chf_kwh": 0.2}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    issue_id = "recalculate_01TESTENTRY"
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.data["valid_from"] == "2026-09-02"

    client = await hass_client()
    resp = await client.post(
        "/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": issue_id}
    )
    flow = await resp.json()
    assert flow["step_id"] == "confirm"
    assert float(flow["description_placeholders"]["difference"]) > 0
    resp = await client.post(f"/api/repairs/issues/fix/{flow['flow_id']}", json={})
    assert (await resp.json())["type"] == "create_entry"
    await hass.async_block_till_done(wait_background_tasks=True)
    entry = hass.config_entries.async_get_entry(loaded.entry_id)
    report = entry.runtime_data.coordinator.engine.state.last_report
    assert report is not None
    assert report.start == local(2026, 9, 2)
    assert not issue_registry.async_get_issue(DOMAIN, issue_id)
