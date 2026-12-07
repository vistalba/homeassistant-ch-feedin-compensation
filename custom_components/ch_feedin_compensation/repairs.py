"""Repair flows of the Swiss Feed-in Compensation integration."""

from __future__ import annotations

from datetime import date
from typing import Any

import voluptuous as vol

from ch_feedin_compensation.timeutil import local_midnight_utc
from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import DOMAIN

RECALCULATE = "recalculate"


def recalculate_issue_id(entry_id: str) -> str:
    """Return the issue id of a pending recalculation."""
    return f"{RECALCULATE}_{entry_id}"


@callback
def async_create_recalculate_issue(
    hass: HomeAssistant, entry: ConfigEntry, valid_from: str
) -> None:
    """Offer a recalculation from ``valid_from`` (keeps the earliest date)."""
    issue_id = recalculate_issue_id(entry.entry_id)
    existing = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    if existing is not None and existing.data:
        valid_from = min(valid_from, str(existing.data["valid_from"]))
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=True,
        is_persistent=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key=RECALCULATE,
        translation_placeholders={"title": entry.title, "valid_from": valid_from},
        data={"entry_id": entry.entry_id, "valid_from": valid_from},
    )


class RecalculateRepairFlow(RepairsFlow):
    """Show the effect of a recalculation and run it on confirmation."""

    def __init__(self, entry_id: str, valid_from: str) -> None:
        """Initialise the flow."""
        self._entry_id = entry_id
        self._valid_from = valid_from

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Start with the preview."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Preview (dry run) and confirm."""
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")
        coordinator = entry.runtime_data.coordinator
        start = local_midnight_utc(date.fromisoformat(self._valid_from))
        if user_input is not None:
            await coordinator.engine.async_backfill(
                coordinator.history, start, None, dt_util.utcnow(), dry_run=False
            )
            await entry.runtime_data.cache.async_save()
            await coordinator.async_refresh()
            return self.async_create_entry(data={})
        report = await coordinator.engine.async_backfill(
            coordinator.history, start, None, dt_util.utcnow(), dry_run=True
        )
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "title": entry.title,
                "valid_from": self._valid_from,
                "old_total": f"{report.old_total:.2f}",
                "new_total": f"{report.new_total:.2f}",
                "difference": f"{report.difference:+.2f}",
            },
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    """Create the repair flow."""
    assert data is not None
    return RecalculateRepairFlow(str(data["entry_id"]), str(data["valid_from"]))
