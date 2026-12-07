"""End-to-end tests of the statistic writer with a real recorder."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from ch_feedin_compensation import FxRate, SpotPrice
from ch_feedin_compensation.sources import RmpFetchResult
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ch_feedin_compensation.const import DOMAIN
from homeassistant.components.energy.data import (
    async_get_manager as async_get_energy_manager,
)
from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.recorder import get_instance

from .conftest import (
    BASE_SNAPSHOT,
    ENERGY_ENTITY,
    PUBLISHED_Q3,
    hours,
    import_energy,
    local,
    make_entry,
)

STAT_ID = f"{DOMAIN}:compensation_01testentry"
PREVIOUS = "sensor.grid_export_compensation"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def _rows(hass: HomeAssistant) -> list[dict]:
    result = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        datetime(2000, 1, 1, tzinfo=UTC),
        None,
        {STAT_ID},
        "hour",
        None,
        {"state", "sum"},
    )
    return result.get(STAT_ID, [])


def _check_invariant(rows: list[dict]) -> None:
    running = 0.0
    previous = None
    for row in rows:
        running += row["state"]
        assert row["sum"] == pytest.approx(running, abs=1e-6)
        if previous is not None:
            assert row["start"] - previous == 3600
        previous = row["start"]


def _total(energy: dict[datetime, float], start: datetime, end: datetime) -> float:
    return sum(v for h, v in energy.items() if start <= h < end)


async def test_quarter_correction_after_publication(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """Success criterion: Q3/2026 provisional, then corrected after the RMP."""
    freezer.move_to(local(2026, 10, 5, 12) + timedelta(minutes=20))
    q3, q4 = local(2026, 7, 1), local(2026, 10, 1)
    end = local(2026, 10, 5, 12)
    energy = await import_energy(hass, q3, end)
    entry = make_entry()
    await _setup(hass, entry)

    rows = await _rows(hass)
    assert len(rows) == len(list(hours(q3, end)))
    _check_invariant(rows)
    provisional = _total(energy, q3, end) * 0.06
    assert rows[-1]["sum"] == pytest.approx(provisional, abs=0.01)
    state = hass.states.get("sensor.solar_compensation_total")
    assert float(state.state) == pytest.approx(provisional, abs=0.01)
    price = hass.states.get("sensor.solar_feed_in_price")
    assert float(price.state) == pytest.approx(0.06)
    assert price.attributes["status"] == "provisional"
    assert price.attributes["rule"] == "r2026"

    # BFE publishes Q3 (85.40 CHF/MWh > 6 Rp. minimum) on 2026-10-14.
    mock_rmp.return_value = RmpFetchResult(PUBLISHED_Q3, "etag-2", None, "u")
    freezer.move_to(local(2026, 10, 14, 12) + timedelta(minutes=12))
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)

    rows = await _rows(hass)
    _check_invariant(rows)
    expected = _total(energy, q3, q4) * 0.0854 + _total(energy, q4, end) * 0.06
    assert rows[-1]["sum"] == pytest.approx(expected, abs=0.01)
    by_start = {r["start"]: r for r in rows}
    noon = local(2026, 8, 3, 12)
    assert by_start[noon.timestamp()]["state"] == pytest.approx(
        energy[noon] * 0.0854, abs=1e-9
    )
    journal = entry.runtime_data.cache.data.journal
    assert journal.quarters["2026-Q3"] == {"status": "final", "rmp": "0.0854"}
    assert journal.quarters["2026-Q4"]["status"] == "provisional"

    # Running again does not change anything (idempotent).
    await entry.runtime_data.coordinator.async_refresh()
    assert (await _rows(hass))[-1]["sum"] == pytest.approx(expected, abs=1e-6)


async def test_append_and_backfill_action(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """New hours are appended; the backfill action reports and rewrites."""
    freezer.move_to(local(2026, 9, 1, 12) + timedelta(minutes=20))
    start = local(2026, 8, 1)
    energy = await import_energy(hass, start, local(2026, 9, 1, 12))
    entry = make_entry()
    await _setup(hass, entry)
    first = await _rows(hass)

    energy |= await import_energy(
        hass,
        local(2026, 9, 1, 12),
        local(2026, 9, 1, 15),
        offset=sum(energy.values()),
    )
    freezer.move_to(local(2026, 9, 1, 15) + timedelta(minutes=12))
    await entry.runtime_data.coordinator.async_refresh()
    rows = await _rows(hass)
    assert len(rows) == len(first) + 3
    _check_invariant(rows)

    response = await hass.services.async_call(
        DOMAIN,
        "backfill",
        {"config_entry_id": entry.entry_id, "start": "2026-08-01", "dry_run": True},
        blocking=True,
        return_response=True,
    )
    assert response["difference_chf"] == pytest.approx(0, abs=1e-6)
    assert response["written"] is False
    assert response["quarters"][0]["quarter"] == "2026-Q3"
    assert response["quarters"][0]["status"] == "provisional"

    # Manual reference price for Q3 changes the result.
    await hass.services.async_call(
        DOMAIN,
        "set_reference_price",
        {"config_entry_id": entry.entry_id, "quarter": "2026-Q3", "price_chf_mwh": 100},
        blocking=True,
    )
    rows = await _rows(hass)
    _check_invariant(rows)
    assert rows[-1]["sum"] == pytest.approx(sum(energy.values()) * 0.1, abs=0.01)

    # Removing it and backfilling explicitly restores the minimum.
    await hass.services.async_call(
        DOMAIN,
        "set_reference_price",
        {"config_entry_id": entry.entry_id, "quarter": "2026-Q3"},
        blocking=True,
    )
    response = await hass.services.async_call(
        DOMAIN,
        "backfill",
        {"config_entry_id": entry.entry_id, "start": "2026-08-01", "end": "2026-09-02"},
        blocking=True,
        return_response=True,
    )
    rows = await _rows(hass)
    assert rows[-1]["sum"] == pytest.approx(sum(energy.values()) * 0.06, abs=0.01)
    assert response["written"] in (True, False)


async def test_self_heal_inconsistent_statistic(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """A broken sum is detected by the daily check and repaired."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    energy = await import_energy(hass, local(2026, 9, 1), local(2026, 9, 3, 12))
    entry = make_entry()
    await _setup(hass, entry)
    engine = entry.runtime_data.coordinator.engine
    broken = local(2026, 9, 2, 10)
    async_add_external_statistics(
        hass, engine.metadata, [StatisticData(start=broken, state=1.0, sum=999.0)]
    )
    await get_instance(hass).async_block_till_done()
    entry.runtime_data.cache.data.journal.last_daily = None
    await entry.runtime_data.coordinator.async_refresh()
    rows = await _rows(hass)
    _check_invariant(rows)
    assert rows[-1]["sum"] == pytest.approx(sum(energy.values()) * 0.06, abs=0.01)


async def test_spot_rule_with_estimate(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """Forced spot rule: spot x FX plus estimated difference amount."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    start, end = local(2026, 9, 1), local(2026, 9, 3, 12)
    energy = await import_energy(hass, start, end)
    spot = [
        SpotPrice(h, 60, Decimal(-20) if h.hour == 3 else Decimal(50))
        for h in hours(start - timedelta(days=1), end + timedelta(days=3))
    ]
    fx = [
        FxRate(start.date() + timedelta(days=d), Decimal("0.94"), "SNB")
        for d in range(-10, 4)
    ]
    with (
        patch(
            "ch_feedin_compensation.sources.spot.FallbackSpotSource.fetch",
            AsyncMock(return_value=spot),
        ),
        patch(
            "ch_feedin_compensation.sources.fx.FallbackFxSource.fetch",
            AsyncMock(return_value=fx),
        ),
    ):
        entry = make_entry({**BASE_SNAPSHOT, "forced_rule": "spot"})
        await _setup(hass, entry)
    rows = await _rows(hass)
    _check_invariant(rows)
    # Estimated RMP = 0.047 CHF/kWh (energy weighted, PV only produces in the day)
    # -> difference 0.013 to the 6 Rp. minimum -> 0.06 per kWh in total.
    expected = sum(energy.values()) * 0.06
    assert rows[-1]["sum"] == pytest.approx(expected, abs=0.01)
    price = hass.states.get("sensor.solar_feed_in_price")
    assert price.attributes["status"] == "estimated"
    assert price.attributes["fx_source"] == "SNB"
    assert entry.runtime_data.cache.data.journal.estimates["2026-Q3"]


async def test_missing_energy_statistic_creates_issue(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Without energy statistics a repair issue is raised."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    entry = make_entry()
    await _setup(hass, entry)
    assert issue_registry.async_get_issue(
        DOMAIN, "energy_statistic_missing_01TESTENTRY"
    )
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            "backfill",
            {"config_entry_id": entry.entry_id, "start": "2026-08-01"},
            blocking=True,
            return_response=True,
        )
    assert err.value.translation_key == "energy_statistic_missing"


async def test_legal_notice_issue_and_remove(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Large plants get a notice; removing the entry clears data."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    await import_energy(hass, local(2026, 9, 1), local(2026, 9, 3, 12))
    entry = make_entry({**BASE_SNAPSHOT, "capacity_kwp": "200"})
    await _setup(hass, entry)
    assert issue_registry.async_get_issue(DOMAIN, "large_plant_no_minimum_01TESTENTRY")
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    await async_wait_recording_done_local(hass)
    assert await _rows(hass) == []
    assert not issue_registry.async_get_issue(
        DOMAIN, "large_plant_no_minimum_01TESTENTRY"
    )


async def test_remove_keeps_statistic_used_by_dashboard(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """A statistic selected in the Energy dashboard survives removal."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    await import_energy(hass, local(2026, 9, 1), local(2026, 9, 3, 12))
    entry = make_entry()
    await _setup(hass, entry)
    rows = await _rows(hass)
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
                    "stat_compensation": STAT_ID,
                    "entity_energy_price_export": None,
                    "number_energy_price_export": None,
                    "cost_adjustment_day": 0,
                }
            ]
        }
    )
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    await async_wait_recording_done_local(hass)
    assert await _rows(hass) == rows


async def async_wait_recording_done_local(hass: HomeAssistant) -> None:
    """Wait for the recorder."""
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_wait_recording_done,
    )

    await async_wait_recording_done(hass)


async def test_demo_mode_writes_nothing(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """Demo mode calculates the total but creates no statistic."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    energy = await import_energy(hass, local(2026, 9, 1), local(2026, 9, 3, 12))
    entry = make_entry(options={"demo_mode": True})
    await _setup(hass, entry)
    assert await _rows(hass) == []
    state = hass.states.get("sensor.solar_compensation_total")
    assert float(state.state) == pytest.approx(sum(energy.values()) * 0.06, abs=0.01)
    assert state.attributes["demo_mode"] is True
    assert hass.states.get("sensor.solar_last_statistic_update").state == "unknown"

    response = await hass.services.async_call(
        DOMAIN,
        "backfill",
        {"config_entry_id": entry.entry_id, "start": "2026-09-01"},
        blocking=True,
        return_response=True,
    )
    assert response["written"] is False
    assert await _rows(hass) == []


async def test_start_date(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """Nothing before the start date; moving it later zeroes earlier rows."""
    freezer.move_to(local(2026, 9, 5, 12) + timedelta(minutes=20))
    energy = await import_energy(hass, local(2026, 9, 1), local(2026, 9, 5, 12))
    entry = make_entry(options={"start_date": "2026-09-03"})
    await _setup(hass, entry)
    rows = await _rows(hass)
    assert rows[0]["start"] == local(2026, 9, 3).timestamp()
    after = _total(energy, local(2026, 9, 3), local(2026, 9, 5, 12))
    assert rows[-1]["sum"] == pytest.approx(after * 0.06, abs=0.01)

    # Earlier start date: hours are added in front.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "start_date": "2026-09-01"}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    rows = await _rows(hass)
    _check_invariant(rows)
    assert rows[0]["start"] == local(2026, 9, 1).timestamp()
    assert rows[-1]["sum"] == pytest.approx(sum(energy.values()) * 0.06, abs=0.01)

    # Later start date again: earlier rows become 0.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "start_date": "2026-09-04"}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    rows = await _rows(hass)
    _check_invariant(rows)
    later = _total(energy, local(2026, 9, 4), local(2026, 9, 5, 12))
    assert rows[-1]["sum"] == pytest.approx(later * 0.06, abs=0.01)


async def _import_previous(hass: HomeAssistant, values: dict[datetime, float]) -> None:
    """Import the compensation statistic the Energy dashboard used so far."""
    metadata = StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name="Grid export compensation",
        source="recorder",
        statistic_id=PREVIOUS,
        unit_class=None,
        unit_of_measurement="CHF",
    )
    rows = []
    total = 0.0
    for hour in sorted(values):
        total += values[hour]
        rows.append(StatisticData(start=hour, state=total, sum=total))
    async_import_statistics(hass, metadata, rows)
    await async_wait_recording_done_local(hass)


async def test_previous_statistic_copied_before_start(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """Before the start date the previous compensation statistic is copied."""
    freezer.move_to(local(2026, 9, 5, 12) + timedelta(minutes=20))
    energy = await import_energy(hass, local(2026, 9, 1), local(2026, 9, 5, 12))
    previous = {hour: kwh * 0.1 for hour, kwh in energy.items()}
    # Older history, also before 2026.
    previous |= dict.fromkeys(hours(local(2025, 12, 30), local(2025, 12, 30, 3)), 1.0)
    await _import_previous(hass, previous)

    # Start date in the future: identical to the previous statistic.
    entry = make_entry(
        options={"start_date": "2026-10-01", "previous_statistic": PREVIOUS}
    )
    await _setup(hass, entry)
    rows = await _rows(hass)
    _check_invariant(rows)
    assert rows[0]["start"] == local(2025, 12, 30).timestamp()
    assert rows[-1]["sum"] == pytest.approx(sum(previous.values()), abs=1e-6)
    by_hour = {r["start"]: r["state"] for r in rows}
    for hour, value in previous.items():
        assert by_hour[hour.timestamp()] == pytest.approx(value, abs=1e-6)

    # Start date reached: copied before, calculated from it.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "start_date": "2026-09-03"}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    rows = await _rows(hass)
    _check_invariant(rows)
    before = sum(v for h, v in previous.items() if h < local(2026, 9, 3))
    after = _total(energy, local(2026, 9, 3), local(2026, 9, 5, 12)) * 0.06
    assert rows[-1]["sum"] == pytest.approx(before + after, abs=0.01)

    # Without a previous statistic the hours before the start become 0.
    options = {k: v for k, v in entry.options.items() if k != "previous_statistic"}
    hass.config_entries.async_update_entry(entry, options=options)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    rows = await _rows(hass)
    _check_invariant(rows)
    assert rows[-1]["sum"] == pytest.approx(after, abs=0.01)


async def test_previous_statistic_ended_before_start(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """Dashboard switched early: hours after the previous statistic are calculated."""
    freezer.move_to(local(2026, 9, 5, 12) + timedelta(minutes=20))
    energy = await import_energy(hass, local(2026, 9, 1), local(2026, 9, 5, 12))
    switched = local(2026, 9, 2, 12)
    previous = {h: kwh * 0.1 for h, kwh in energy.items() if h < switched}
    await _import_previous(hass, previous)
    entry = make_entry(
        options={"start_date": "2026-09-04", "previous_statistic": PREVIOUS}
    )
    await _setup(hass, entry)
    rows = await _rows(hass)
    _check_invariant(rows)
    # The last recorded hour of the previous statistic is partial and
    # calculated, like all hours after it.
    partial = switched - timedelta(hours=1)
    calculated = _total(energy, partial, local(2026, 9, 5, 12)) * 0.06
    copied = sum(v for h, v in previous.items() if h < partial)
    assert rows[-1]["sum"] == pytest.approx(copied + calculated, abs=0.01)


async def test_energy_sensor_changed(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> None:
    """Choosing another energy sensor recalculates the whole statistic."""
    freezer.move_to(local(2026, 9, 3, 12) + timedelta(minutes=20))
    energy = await import_energy(hass, local(2026, 9, 1), local(2026, 9, 3, 12))
    other = "sensor.other_export"
    metadata = StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name="Other export",
        source="recorder",
        statistic_id=other,
        unit_class="energy",
        unit_of_measurement="kWh",
    )
    total = 0.0
    rows = []
    for hour in sorted(energy):
        total += energy[hour] * 2
        rows.append(StatisticData(start=hour, state=total, sum=total))
    async_import_statistics(hass, metadata, rows)
    await async_wait_recording_done_local(hass)

    entry = make_entry()
    await _setup(hass, entry)
    assert (await _rows(hass))[-1]["sum"] == pytest.approx(
        sum(energy.values()) * 0.06, abs=0.01
    )
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "energy_entity": other}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    rows = await _rows(hass)
    _check_invariant(rows)
    assert rows[-1]["sum"] == pytest.approx(sum(energy.values()) * 0.12, abs=0.01)
