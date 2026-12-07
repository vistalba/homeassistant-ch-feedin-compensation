"""The Swiss Feed-in Compensation integration."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.energy.data import (
    async_get_manager as async_get_energy_manager,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.helpers.recorder import get_instance
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, LOGGER, UPDATE_MINUTE
from .coordinator import FeedinCoordinator
from .services import async_setup_services
from .store import CacheStore

PLATFORMS: list[Platform] = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass(slots=True)
class FeedinRuntimeData:
    """Runtime data of a config entry."""

    coordinator: FeedinCoordinator
    cache: CacheStore


type FeedinConfigEntry = ConfigEntry[FeedinRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FeedinConfigEntry) -> bool:
    """Set up a plant from a config entry."""
    cache = CacheStore(hass, entry.entry_id)
    await cache.async_load()
    coordinator = FeedinCoordinator(hass, entry, cache)
    entry.runtime_data = FeedinRuntimeData(coordinator, cache)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def _refresh(_now: datetime | HomeAssistant | None = None) -> None:
        entry.async_create_background_task(
            hass, coordinator.async_refresh(), f"{DOMAIN}_refresh_{entry.entry_id}"
        )

    # The recorder compiles hourly statistics a few minutes after the hour.
    entry.async_on_unload(
        async_track_utc_time_change(hass, _refresh, minute=UPDATE_MINUTE, second=0)
    )
    entry.async_on_unload(async_at_started(hass, _refresh))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FeedinConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove stored data and the statistic of a deleted entry."""
    await CacheStore(hass, entry.entry_id).async_remove()
    statistic_id = f"{DOMAIN}:compensation_{entry.entry_id.lower()}"
    prefs: Mapping[str, Any] = (await async_get_energy_manager(hass)).data or {}
    if any(
        source.get("stat_compensation") == statistic_id
        for source in prefs.get("energy_sources", [])
    ):
        # Still shown in the Energy dashboard: keep its history.
        LOGGER.info("Keeping %s, it is used by the Energy dashboard", statistic_id)
    else:
        get_instance(hass).async_clear_statistics([statistic_id])
    for issue_id in list(ir.async_get(hass).issues):
        if issue_id[0] == DOMAIN and issue_id[1].endswith(entry.entry_id):
            ir.async_delete_issue(hass, DOMAIN, issue_id[1])
