"""Actions of the Swiss Feed-in Compensation integration."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from ch_feedin_compensation import Quarter
from ch_feedin_compensation.timeutil import local_midnight_utc
from homeassistant.components.energy.data import (
    async_get_manager as async_get_energy_manager,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .config_flow import suggest_previous_statistic
from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_DRY_RUN,
    ATTR_END,
    ATTR_PRICE,
    ATTR_QUARTER,
    ATTR_START,
    ATTR_STATISTIC_ID,
    CONF_PREVIOUS_STATISTIC,
    DOMAIN,
    SERVICE_BACKFILL,
    SERVICE_HAND_BACK,
    SERVICE_REFRESH,
    SERVICE_SET_REFERENCE_PRICE,
)
from .handback import async_hand_back

if TYPE_CHECKING:
    from . import FeedinConfigEntry

BACKFILL_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_START): cv.date,
        vol.Optional(ATTR_END): cv.date,
        vol.Optional(ATTR_DRY_RUN, default=False): cv.boolean,
    }
)
HAND_BACK_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_STATISTIC_ID): cv.string,
        vol.Optional(ATTR_DRY_RUN, default=True): cv.boolean,
    }
)
REFRESH_SCHEMA = vol.Schema({vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string})
SET_PRICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_QUARTER): cv.string,
        vol.Optional(ATTR_PRICE): vol.Coerce(float),
    }
)


def _entry(hass: HomeAssistant, call: ServiceCall) -> FeedinConfigEntry:
    entry_id = call.data[ATTR_CONFIG_ENTRY_ID]
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_found",
            translation_placeholders={"entry_id": entry_id},
        )
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"title": entry.title},
        )
    return entry


async def _async_backfill(call: ServiceCall) -> ServiceResponse:
    entry = _entry(call.hass, call)
    start: date = call.data[ATTR_START]
    end: date | None = call.data.get(ATTR_END)
    if end is not None and end < start:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="end_before_start"
        )
    coordinator = entry.runtime_data.coordinator
    report = await coordinator.engine.async_backfill(
        coordinator.history,
        local_midnight_utc(start),
        None if end is None else local_midnight_utc(end),
        dt_util.utcnow(),
        dry_run=call.data[ATTR_DRY_RUN],
    )
    if report.written:
        await entry.runtime_data.cache.async_save()
        await coordinator.async_refresh()
    return report.as_dict()


async def _async_hand_back(call: ServiceCall) -> ServiceResponse:
    entry = _entry(call.hass, call)
    coordinator = entry.runtime_data.coordinator
    engine = coordinator.engine
    target = (
        call.data.get(ATTR_STATISTIC_ID)
        or entry.options.get(CONF_PREVIOUS_STATISTIC)
        or await suggest_previous_statistic(call.hass, engine.energy_entity)
        or f"{engine.energy_entity}_compensation"
    )
    if target == engine.statistic_id:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="hand_back_to_itself"
        )
    prefs: Mapping[str, Any] = (await async_get_energy_manager(call.hass)).data or {}
    if any(
        source.get("stat_compensation") == engine.statistic_id
        for source in prefs.get("energy_sources", [])
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="hand_back_dashboard_in_use"
        )
    dry_run = call.data[ATTR_DRY_RUN] or not engine.write_enabled
    async with engine.lock:
        report = await async_hand_back(engine, target, dry_run=dry_run)
    if report.written:
        await entry.runtime_data.cache.async_save()
    return report.as_dict()


async def _async_refresh(call: ServiceCall) -> None:
    entry = _entry(call.hass, call)
    await entry.runtime_data.coordinator.async_force_reference_prices()


async def _async_set_reference_price(call: ServiceCall) -> None:
    entry = _entry(call.hass, call)
    try:
        quarter = Quarter.parse(call.data[ATTR_QUARTER])
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_quarter",
            translation_placeholders={"quarter": call.data[ATTR_QUARTER]},
        ) from err
    cache = entry.runtime_data.cache
    raw = call.data.get(ATTR_PRICE)
    if raw is None:
        cache.data.manual_rmp.pop(str(quarter), None)
    else:
        try:
            cache.data.manual_rmp[str(quarter)] = Decimal(str(raw))
        except InvalidOperation as err:  # pragma: no cover - coerced to float
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_price"
            ) from err
    coordinator = entry.runtime_data.coordinator
    coordinator.engine.mark_dirty(quarter.start)
    await cache.async_save()
    await coordinator.async_refresh()


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_BACKFILL,
        _async_backfill,
        schema=BACKFILL_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_REFRESH, _async_refresh, schema=REFRESH_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_HAND_BACK,
        _async_hand_back,
        schema=HAND_BACK_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_REFERENCE_PRICE,
        _async_set_reference_price,
        schema=SET_PRICE_SCHEMA,
    )
