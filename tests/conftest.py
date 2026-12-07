"""Fixtures for the Swiss Feed-in Compensation tests."""

from __future__ import annotations

from collections.abc import Generator, Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from ch_feedin_compensation import Quarter, ReferencePrice, Technology
from ch_feedin_compensation.sources import RmpFetchResult
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.ch_feedin_compensation.const import (
    CONF_ENERGY_ENTITY,
    CONF_HISTORY,
    DOMAIN,
)
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant

ZURICH = ZoneInfo("Europe/Zurich")
ENERGY_ENTITY = "sensor.grid_export"
PV = Technology.PHOTOVOLTAIC

BASE_SNAPSHOT = {
    "valid_from": "2026-01-01",
    "technology": "photovoltaic",
    "capacity_kwp": "12",
    "self_consumption": True,
    "commissioning_date": "2020-05-01",
    "billing_mode": "legal",
}


@pytest.fixture
async def env(hass: HomeAssistant, enable_custom_integrations: None) -> None:
    """Enable custom integrations and use the Swiss time zone.

    Not autouse: tests with ``recorder_mock`` must request it before ``hass``.
    """
    await hass.config.async_set_time_zone("Europe/Zurich")


def rmp_table(
    *items: tuple[str, str],
) -> dict[tuple[Quarter, Technology], ReferencePrice]:
    """Build a reference price table for photovoltaics."""
    table = {}
    for quarter, price in items:
        q = Quarter.parse(quarter)
        table[(q, PV)] = ReferencePrice(q, PV, Decimal(price))
    return table


PUBLISHED_Q2 = rmp_table(("2026-Q1", "93.10"), ("2026-Q2", "38.96"))
PUBLISHED_Q3 = rmp_table(
    ("2026-Q1", "93.10"), ("2026-Q2", "38.96"), ("2026-Q3", "85.40")
)


@pytest.fixture
def mock_rmp() -> Generator[AsyncMock]:
    """Mock the BFE download (tables are set by the test)."""
    mock = AsyncMock(
        return_value=RmpFetchResult(PUBLISHED_Q2, "etag-1", None, "https://bfe.test")
    )
    with (
        patch("ch_feedin_compensation.sources.rmp.BfeReferencePriceClient.fetch", mock),
        patch(
            "ch_feedin_compensation.sources.rmp.BfeReferencePriceClient.resolve_url",
            AsyncMock(return_value="https://bfe.test"),
        ),
    ):
        yield mock


def make_entry(
    snapshot: dict | None = None, data: dict | None = None, options: dict | None = None
) -> MockConfigEntry:
    """Create a config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Solar",
        unique_id=ENERGY_ENTITY,
        data={CONF_ENERGY_ENTITY: ENERGY_ENTITY, **(data or {})},
        options={CONF_HISTORY: [snapshot or BASE_SNAPSHOT], **(options or {})},
        entry_id="01TESTENTRY",
    )


def pv_kwh(hour: datetime) -> float:
    """Synthetic PV feed-in profile (kWh per hour)."""
    local = hour.astimezone(ZURICH).hour
    if 8 <= local < 18:
        return round(1.5 + 0.25 * (local - 8) * (17 - local) / 4, 3)
    return 0.0


def hours(start: datetime, end: datetime) -> Iterable[datetime]:
    """Iterate UTC hours."""
    current = start
    while current < end:
        yield current
        current += timedelta(hours=1)


def local(year: int, month: int, day: int, hour: int = 0) -> datetime:
    """Return a Zurich time as UTC."""
    return datetime(year, month, day, hour, tzinfo=ZURICH).astimezone(UTC)


async def import_energy(
    hass: HomeAssistant, start: datetime, end: datetime, offset: float = 0.0
) -> dict[datetime, float]:
    """Import hourly energy statistics for the export sensor."""
    metadata = StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name="Grid export",
        source="recorder",
        statistic_id=ENERGY_ENTITY,
        unit_class="energy",
        unit_of_measurement="kWh",
    )
    rows = []
    values = {}
    total = offset
    for hour in hours(start, end):
        kwh = pv_kwh(hour)
        total += kwh
        values[hour] = kwh
        rows.append(StatisticData(start=hour, state=total, sum=total))
    async_import_statistics(hass, metadata, rows)
    await async_wait_recording_done(hass)
    return values
