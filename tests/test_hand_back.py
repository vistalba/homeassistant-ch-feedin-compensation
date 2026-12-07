"""Scenarios for handing the history back to Home Assistant's own statistic.

Uses the real Energy integration (cost sensor), the real recorder compile
(5-minute and hourly statistics) and the integration together.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import pairwise
from unittest.mock import AsyncMock

from ch_feedin_compensation.sources import RmpFetchResult
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)

from custom_components.ch_feedin_compensation.const import DOMAIN
from homeassistant.components.energy.data import EnergyManager, async_get_manager
from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.db_schema import StatisticsShortTerm
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.components.recorder.util import session_scope
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import get_instance
from homeassistant.setup import async_setup_component

from .conftest import ENERGY_ENTITY, PUBLISHED_Q3, local, make_entry

HA_STAT = f"{ENERGY_ENTITY}_compensation"
OUR_STAT = f"{DOMAIN}:compensation_01testentry"
FIVE = timedelta(minutes=5)
HOUR = timedelta(hours=1)
T0 = local(2026, 9, 1, 0)
HA_RATE = 0.1
DEBUG = False


def grid(**compensation: object) -> dict:
    """Energy preferences with one grid connection."""
    return {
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
                "number_energy_price_export": None,
                "cost_adjustment_day": 0,
                **compensation,
            }
        ]
    }


class Lab:
    """Meter, Energy configuration and integration in one place."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.kwh = 1000.0
        self.now = T0
        self.manager: EnergyManager
        self.entry: MockConfigEntry

    def _set_meter(self) -> None:
        self.hass.states.async_set(
            ENERGY_ENTITY,
            f"{self.kwh:.4f}",
            {
                "unit_of_measurement": "kWh",
                "device_class": "energy",
                "state_class": "total_increasing",
            },
        )

    async def start(self) -> None:
        self.freezer.move_to(T0 - FIVE)
        self._set_meter()
        assert await async_setup_component(self.hass, "energy", {})
        self.manager = await async_get_manager(self.hass)
        await self.ha_rate()

    async def ha_rate(self) -> None:
        """Energy dashboard uses Home Assistant's own compensation."""
        await self.manager.async_update(grid(number_energy_price_export=HA_RATE))
        await self.hass.async_block_till_done()

    async def use_integration(self) -> None:
        """Energy dashboard uses the integration's statistic."""
        await self.manager.async_update(grid(stat_compensation=OUR_STAT))
        await self.hass.async_block_till_done()

    async def add_integration(self, start_date: str, **options: object) -> None:
        self.entry = make_entry(
            options={
                "start_date": start_date,
                "previous_statistic": HA_STAT,
                "demo_mode": False,
                **options,
            }
        )
        self.entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def run(self, hours: float) -> None:
        """Feed in 1 kWh per hour and compile statistics every 5 minutes."""
        end = self.now + timedelta(hours=hours)
        while self.now < end:
            self.freezer.move_to(self.now + timedelta(seconds=10))
            self.kwh += 1 / 12
            self._set_meter()
            await self.hass.async_block_till_done()
            self.freezer.move_to(self.now + FIVE)
            do_adhoc_statistics(self.hass, start=self.now)
            await async_wait_recording_done(self.hass)
            self.now += FIVE
        if hasattr(self, "entry"):
            self.freezer.move_to(self.now + timedelta(minutes=1))
            await self.entry.runtime_data.coordinator.async_refresh()
            await self.hass.async_block_till_done(wait_background_tasks=True)

    async def purge_short_term(self) -> None:
        """Simulate the recorder purge (5-minute statistics older than 10 days)."""

        def _purge() -> None:
            with session_scope(session=get_instance(self.hass).get_session()) as s:
                s.query(StatisticsShortTerm).delete()

        await get_instance(self.hass).async_add_executor_job(_purge)

    async def hand_back(self, dry_run: bool = False) -> dict:
        response = await self.hass.services.async_call(
            DOMAIN,
            "hand_back",
            {"config_entry_id": self.entry.entry_id, "dry_run": dry_run},
            blocking=True,
            return_response=True,
        )
        await async_wait_recording_done(self.hass)
        return response

    async def changes(self, statistic_id: str) -> dict[datetime, float]:
        result = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period,
            self.hass,
            local(2026, 1, 1),
            None,
            {statistic_id},
            "hour",
            None,
            {"change"},
        )
        return {
            datetime.fromtimestamp(r["start"], UTC): r["change"]
            for r in result.get(statistic_id, [])
        }


@pytest.fixture
async def lab(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    env: None,
    freezer: FrozenDateTimeFactory,
    mock_rmp: AsyncMock,
) -> Lab:
    """Return a started lab."""
    lab = Lab(hass, freezer)
    await lab.start()
    return lab


def assert_continuous(changes: dict[datetime, float]) -> None:
    """No negative hour, no gap."""
    hours = sorted(changes)
    for previous, hour in pairwise(hours):
        assert hour - previous == HOUR, f"gap after {previous}"
    for hour, change in changes.items():
        assert change >= -1e-9, f"negative change {change} at {hour}"


async def assert_handed_back(lab: Lab, resumed: datetime) -> None:
    """HA equals the integration before ``resumed``, its own rate afterwards."""
    ha = await lab.changes(HA_STAT)
    ours = await lab.changes(OUR_STAT)
    if DEBUG:
        for hour in sorted(set(ha) | set(ours)):
            print(hour.isoformat(), ha.get(hour), ours.get(hour))
    assert_continuous(ha)
    for hour, change in ours.items():
        if hour < resumed:
            assert ha[hour] == pytest.approx(change, abs=1e-6), hour
    # Every hour fed in is compensated (also the hour of the switch).
    for hour, change in ha.items():
        if hour >= T0:
            assert change > 0.05, hour
    for hour, change in ha.items():
        if hour > resumed:
            assert change == pytest.approx(HA_RATE, abs=1e-6), hour


# -- behaviour of Home Assistant without hand-back ----------------------------


@pytest.mark.parametrize("purge", [False, True])
async def test_switch_back_without_hand_back(lab: Lab, purge: bool) -> None:
    """Without hand-back: gap, and after a purge a negative restart."""
    await lab.run(3)
    await lab.use_integration()
    await lab.run(2)
    if purge:
        await lab.purge_short_term()
    await lab.ha_rate()
    await lab.run(2)
    ha = await lab.changes(HA_STAT)
    assert T0 + 4 * HOUR not in ha  # gap while the integration was used
    resumed = min(h for h in ha if h > T0 + 4 * HOUR)
    if purge:
        assert ha[resumed] < 0  # sum restarted at 0
    else:
        assert ha[resumed] >= 0


# -- hand-back scenarios -------------------------------------------------------


@pytest.mark.parametrize("purge", [False, True])
@pytest.mark.parametrize(
    ("start_date", "switch_at"),
    [
        ("2026-09-01", 3),  # switched after the start date
        ("2026-09-02", 3),  # switched before the start date
    ],
)
async def test_hand_back_after_switching_back(
    lab: Lab, purge: bool, start_date: str, switch_at: int
) -> None:
    """Integration period copied, HA's own sums continue without gap or jump."""
    await lab.add_integration(start_date)
    await lab.run(switch_at)
    await lab.use_integration()
    await lab.run(4)
    if purge:
        await lab.purge_short_term()
    await lab.ha_rate()
    await lab.run(2)
    resumed = T0 + (switch_at + 4) * HOUR
    report = await lab.hand_back()
    assert report["written"] is True
    await assert_handed_back(lab, resumed)
    # Home Assistant keeps counting correctly afterwards.
    await lab.run(3)
    await assert_handed_back(lab, resumed)
    # Idempotent.
    again = await lab.hand_back()
    assert again["hours_replaced"] == 0
    assert again["difference_chf"] == pytest.approx(0, abs=1e-6)


async def test_hand_back_never_switched(lab: Lab) -> None:
    """Dashboard never used the integration: HA's values are replaced from the start."""
    await lab.add_integration("2026-09-01")
    await lab.run(5)
    report = await lab.hand_back()
    assert report["written"] is True
    ha = await lab.changes(HA_STAT)
    ours = await lab.changes(OUR_STAT)
    assert_continuous(ha)
    for hour, change in ours.items():
        assert ha[hour] == pytest.approx(change, abs=1e-6)
    await lab.run(2)
    ha = await lab.changes(HA_STAT)
    assert_continuous(ha)
    last = max(ha)
    assert ha[last] == pytest.approx(HA_RATE, abs=1e-6)


async def test_hand_back_dry_run_changes_nothing(lab: Lab) -> None:
    """Dry run reports, writes nothing."""
    await lab.add_integration("2026-09-01")
    await lab.run(2)
    await lab.use_integration()
    await lab.run(2)
    await lab.ha_rate()
    await lab.run(2)
    before = await lab.changes(HA_STAT)
    report = await lab.hand_back(dry_run=True)
    assert report["written"] is False
    assert report["hours_replaced"] > 0
    assert await lab.changes(HA_STAT) == before


async def test_hand_back_refused(lab: Lab) -> None:
    """Dashboard still on the integration, or HA not resumed yet."""
    await lab.add_integration("2026-09-01")
    await lab.run(2)
    await lab.use_integration()
    await lab.run(2)
    with pytest.raises(HomeAssistantError, match="still uses"):
        await lab.hand_back()
    await lab.ha_rate()
    with pytest.raises(HomeAssistantError, match="not recorded"):
        await lab.hand_back()


async def test_hand_back_demo_mode(lab: Lab) -> None:
    """Demo mode: no statistic to hand back."""
    await lab.add_integration("2026-09-01", demo_mode=True)
    await lab.run(2)
    with pytest.raises(HomeAssistantError, match="not written"):
        await lab.hand_back()


async def test_hand_back_after_later_correction(lab: Lab, mock_rmp: AsyncMock) -> None:
    """A reference price published after the hand-back is handed back again."""
    await lab.add_integration("2026-09-01")
    await lab.run(2)
    await lab.use_integration()
    await lab.run(2)
    await lab.ha_rate()
    await lab.run(2)
    resumed = T0 + 4 * HOUR
    await lab.hand_back()
    mock_rmp.return_value = RmpFetchResult(
        PUBLISHED_Q3, "etag-2", None, "https://bfe.test"
    )
    await lab.hass.services.async_call(
        DOMAIN,
        "refresh_reference_prices",
        {"config_entry_id": lab.entry.entry_id},
        blocking=True,
    )
    await lab.hass.async_block_till_done(wait_background_tasks=True)
    report = await lab.hand_back()
    assert report["difference_chf"] > 0
    await assert_handed_back(lab, resumed)


async def test_hand_back_twice_after_switching_again(lab: Lab) -> None:
    """Switched to the integration and back twice, handed back each time."""
    await lab.add_integration("2026-09-01")
    await lab.run(2)
    await lab.use_integration()
    await lab.run(2)
    await lab.ha_rate()
    await lab.run(2)
    await lab.hand_back()
    await lab.use_integration()
    await lab.run(3)
    await lab.purge_short_term()
    await lab.ha_rate()
    await lab.run(2)
    resumed = T0 + 9 * HOUR
    report = await lab.hand_back()
    assert report["written"] is True
    await assert_handed_back(lab, resumed)
