"""Diagnostics of the Swiss Feed-in Compensation integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import FeedinConfigEntry
from .const import CONF_ENTSOE_TOKEN
from .store import serialize

TO_REDACT = {CONF_ENTSOE_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: FeedinConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    runtime = entry.runtime_data
    coordinator = runtime.coordinator
    cache = serialize(runtime.cache.data)
    spot = cache.pop("spot")
    fx = cache.pop("fx")
    engine = coordinator.engine
    report = engine.state.last_report
    return {
        "entry": {
            "title": entry.title,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "statistic_id": engine.statistic_id,
        "state": {
            "total_chf": None
            if engine.state.total_chf is None
            else str(engine.state.total_chf),
            "last_hour": None
            if engine.state.last_hour is None
            else engine.state.last_hour.isoformat(),
            "energy_missing": engine.state.energy_missing,
            "last_report": None if report is None else report.as_dict(),
        },
        "errors": dict(coordinator.errors),
        "cache": cache,
        "spot": {
            "count": len(spot),
            "first": spot[0] if spot else None,
            "last": spot[-1] if spot else None,
        },
        "fx": {"count": len(fx), "last": fx[-5:]},
    }
